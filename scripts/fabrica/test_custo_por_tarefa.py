import io
import json
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from scripts import crew
from scripts.fabrica import __main__ as comando
from scripts.fabrica import custo_por_tarefa, medicao
from scripts.fabrica.test_medicao import DIA, REPO, GitHub, execucao, hora
from scripts.freios.instalar import Falha


def pacote(metricas):
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w") as arquivo:
        arquivo.writestr("tmp123.json", json.dumps({"etapa": "implement", "metricas": metricas}))
    return saida.getvalue()


def contadores(**mudancas):
    base = {"entrada": 10, "cache_escrito": 20, "cache_lido": 30, "saida": 40, "tabela_microusd": 500_000}
    return {**base, **mudancas}


def artefato(numero, run, etapa="implement", **mudancas):
    base = {"id": numero, "name": f"fabrica-{etapa}-{run}-1", "expired": False, "created_at": hora("10:30:00")}
    return {**base, **mudancas}


class ComArtefatos(GitHub):
    def __init__(self, artefatos, ramos=None, **resto):
        super().__init__(**resto)
        self.artefatos, self.ramos = artefatos, ramos or {}

    def __call__(self, caminho):
        if "/actions/artifacts?" in caminho:
            self.pedidos.append(caminho)
            pagina = int(caminho.rsplit("page=", 1)[1])
            return {"total_count": len(self.artefatos), "artifacts": self.artefatos[(pagina - 1) * 100 : pagina * 100]}
        if "/pulls/" in caminho:
            self.pedidos.append(caminho)
            ramo = self.ramos[int(caminho.rsplit("/", 1)[1])]
            return {"head": {"ref": ramo, "repo": {"full_name": REPO}}}
        return super().__call__(caminho)


def medir(github, pacotes):
    def baixar(caminho):
        conteudo = pacotes[int(caminho.split("/")[-2])]
        if isinstance(conteudo, Exception):
            raise conteudo
        return conteudo

    fontes = medicao.Fontes(github, baixar, lambda desde, ate: {})
    return medicao.medir(REPO, medicao.instante(DIA[0]), medicao.instante(DIA[1]), fontes)


class PorTarefa(unittest.TestCase):
    def test_soma_implementacao_e_revisao_na_issue_do_ramo(self):
        github = ComArtefatos(
            [artefato(2, 2, "review"), artefato(1, 1)],
            ramos={90: "agent/issue-12-555"},
            execucoes=[execucao(1), execucao(2)],
        )
        pacotes = {1: pacote(contadores(issue=12)), 2: pacote(contadores(pr=90, tabela_microusd=250_000))}
        medida = medir(github, pacotes)
        self.assertEqual(
            [
                {
                    "tarefa": "#12",
                    "execucoes": 2,
                    "sem_leitura": 0,
                    "entrada": 20,
                    "cache_escrito": 40,
                    "cache_lido": 60,
                    "saida": 80,
                    "tabela_microusd": 750_000,
                }
            ],
            medida["tarefas"],
        )
        self.assertIn(
            "#12: 2 execuções, US$ 0,75, entrada 20, cache escrito 40, cache lido 60, saída 80",
            medicao.texto(medida),
        )

    def test_falta_de_contador_aparece_como_parcial_e_nao_como_zero(self):
        github = ComArtefatos(
            [artefato(3, 3), artefato(2, 2), artefato(1, 1, expired=True)],
            execucoes=[execucao(1), execucao(2), execucao(3)],
        )
        sem_preco = contadores(issue=7, tabela_microusd="sem leitura")
        medida = medir(github, {2: pacote(sem_preco), 3: Falha("sumiu")})
        linhas = {um["tarefa"]: um for um in medida["tarefas"]}
        self.assertEqual(
            (1, 1, 10, None), tuple(linhas["#7"][k] for k in ("execucoes", "sem_leitura", "entrada", "tabela_microusd"))
        )
        self.assertEqual((2, 2, None), tuple(linhas["sem tarefa"][k] for k in ("execucoes", "sem_leitura", "entrada")))
        self.assertIn("#7: 1 execuções, US$ sem dado", medicao.texto(medida))
        self.assertIn("parcial: 1 sem leitura completa", medicao.texto(medida))

    def test_pr_fora_do_padrao_de_ramo_e_lote_nao_inventam_issue(self):
        github = ComArtefatos(
            [artefato(2, 2, "explore"), artefato(1, 1, "review")],
            ramos={90: "pi/qualquer"},
            execucoes=[execucao(1), execucao(2)],
        )
        pacotes = {1: pacote(contadores(pr=90)), 2: pacote(contadores(lote=3, issue="sem leitura"))}
        self.assertEqual({"PR #90", "sem tarefa"}, {um["tarefa"] for um in medir(github, pacotes)["tarefas"]})

    def test_so_conta_artefato_da_fabrica_de_execucao_do_periodo(self):
        antigos = [artefato(n, 999, created_at="2026-12-20T00:00:00Z") for n in range(100, 199)]
        github = ComArtefatos(
            [artefato(1, 1), artefato(2, 555), artefato(3, 1, name="delivery"), *antigos],
            execucoes=[execucao(1)],
        )
        medida = medir(github, {1: pacote(contadores(issue=12))})
        self.assertEqual([("#12", 1)], [(um["tarefa"], um["execucoes"]) for um in medida["tarefas"]])
        self.assertEqual(1, sum("/actions/artifacts?" in pedido for pedido in github.pedidos))

    def test_artefato_repetido_entre_paginas_conta_uma_vez(self):
        outros = [artefato(n, 1, name="delivery") for n in range(100, 199)]
        github = ComArtefatos([*outros, artefato(1, 1), artefato(1, 1)], execucoes=[execucao(1)])
        medida = medir(github, {1: pacote(contadores(issue=12))})
        self.assertEqual(
            [("#12", 1, 500_000)], [(um["tarefa"], um["execucoes"], um["tabela_microusd"]) for um in medida["tarefas"]]
        )
        self.assertEqual(2, sum("/actions/artifacts?" in pedido for pedido in github.pedidos))

    def test_pacote_ilegivel_conta_como_sem_leitura(self):
        github = ComArtefatos([artefato(1, 1)], execucoes=[execucao(1)])
        medida = medir(github, {1: b"nao e zip"})
        self.assertEqual([("sem tarefa", 1)], [(um["tarefa"], um["sem_leitura"]) for um in medida["tarefas"]])


class FontesReais(unittest.TestCase):
    def test_ajuda_do_medir_cita_o_custo_e_a_cota(self):
        self.assertIn("custo por tarefa e cota por mapa", comando.USO)

    def test_download_devolve_os_bytes_e_a_recusa_vira_falha(self):
        respostas = [
            subprocess.CompletedProcess([], 0, b"PK\xff", b""),
            subprocess.CompletedProcess([], 1, b"", b"404"),
        ]
        with mock.patch.object(custo_por_tarefa.subprocess, "run", side_effect=respostas) as rodar:
            self.assertEqual(b"PK\xff", custo_por_tarefa.baixar_do_github("x/1/zip"))
            self.assertEqual(["gh", "api", "x/1/zip"], rodar.call_args.args[0])
            with self.assertRaisesRegex(Falha, "404"):
                custo_por_tarefa.baixar_do_github("x/1/zip")

    def test_cota_dos_mapas_le_o_registro_do_vigia(self):
        registro = {"a#1": {"antes": {"at": hora("10:00:00"), "janelas": {"5h": {"usado": 7, "reset": "depois"}}}}}
        with tempfile.TemporaryDirectory() as pasta, mock.patch.object(crew, "STATE", pasta):
            Path(pasta, "_cota-mapas.json").write_text(json.dumps(registro), encoding="utf-8")
            achados = medicao.cota_dos_mapas(medicao.instante(DIA[0]), medicao.instante(DIA[1]))
        self.assertEqual(registro, achados)
        linhas = custo_por_tarefa.linhas_do_texto([], achados)
        self.assertIn(f"  a#1: antes {hora('10:00:00')}: 5h 7% (reinicia depois); depois ainda sem leitura", linhas)


if __name__ == "__main__":
    unittest.main()
