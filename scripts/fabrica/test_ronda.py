import contextlib
import io
import json
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from scripts.fabrica import ronda
from scripts.fabrica.simulador import GitHubSimulado, Interrompido, Simulador
from scripts.freios.de_fora import ler_lista
from scripts.freios.github_api import ErroDoGitHub

UM = "dono/um"
DOIS = "dono/dois"
LISTA = {
    UM: {"agente": {"botao": "BOTAO_UM", "vagas": 1}},
    DOIS: {"agente": {"botao": "BOTAO_DOIS", "vagas": 1}},
    "dono/so-freios": {"ligado": True},
}
LIGADOS = {"FABRICA_AGENTES": "ligada", "BOTAO_UM": "ligada", "BOTAO_DOIS": "ligada"}
PESSOAS = {"dona": (1, "admin"), "fora": (2, "read")}


def pessoa(nome):
    return {"login": nome, "id": PESSOAS[nome][0]}


class Repo(Simulador):
    def __init__(self, nome):
        super().__init__(nome, {})
        self.issues = {}
        self.comentarios = {}
        self.eventos = {}
        self.hora = 0

    def issue(self, numero, autor="dona"):
        self.issues[numero] = {"number": numero, "state": "open", "user": pessoa(autor), "labels": []}
        self.comentarios[numero] = []
        self.eventos[numero] = []
        return self

    def etiquetar(self, numero, nome, quem="dona", *, por=True):
        marcas = self.issues[numero]["labels"]
        marcas[:] = [m for m in marcas if m["name"] != nome] + ([{"name": nome}] if por else [])
        self.hora += 1
        evento = "labeled" if por else "unlabeled"
        quando = f"2027-01-01T00:{self.hora:02d}:00Z"
        self.eventos[numero].append(
            {"event": evento, "label": {"name": nome}, "actor": pessoa(quem), "created_at": quando}
        )
        return self

    def pedir_trabalho(self, numero, quem="dona", autor="dona"):
        return self.issue(numero, autor).etiquetar(numero, "agent:implement", quem)

    def respostas(self, numero):
        return [c["body"] for c in self.comentarios[numero]]

    def _ler(self, rota):
        partes = urlsplit(rota)
        if partes.path == "issues":
            consulta = parse_qs(partes.query)
            estado, marca = consulta["state"][0], consulta["labels"][0]
            achadas = [
                i
                for i in self.issues.values()
                if estado in ("all", i["state"]) and marca in {m["name"] for m in i["labels"]}
            ]
            return json.loads(json.dumps(achadas if consulta["page"] == ["1"] else []))
        if dono := re.fullmatch(r"collaborators/(.+)/permission", partes.path):
            nome = dono[1]
            return {"permission": PESSOAS[nome][1], "user": pessoa(nome)}
        numero, qual = re.fullmatch(r"issues/(\d+)/(comments|events)", partes.path).groups()
        lista = self.comentarios if qual == "comments" else self.eventos
        return json.loads(json.dumps(lista[int(numero)]))

    def _pela_api(self, metodo, rota, corpo):
        if achada := re.fullmatch(r"issues/(\d+)/comments", rota):
            todos = [c for lista in self.comentarios.values() for c in lista]
            novo = {"id": len(todos) + 1, "author_association": "OWNER", **corpo}
            self.comentarios[int(achada[1])].append(novo)
        elif achada := re.fullmatch(r"issues/comments/(\d+)", rota):
            alvo = [c for lista in self.comentarios.values() for c in lista if c["id"] == int(achada[1])]
            alvo[0].update(corpo)
        elif metodo == "POST" and (achada := re.fullmatch(r"issues/(\d+)/labels", rota)):
            for nome in corpo["labels"]:
                self.etiquetar(int(achada[1]), nome)
        elif metodo == "DELETE" and (achada := re.fullmatch(r"issues/(\d+)/labels/(.+)", rota)):
            self.etiquetar(int(achada[1]), achada[2], por=False)
        else:
            raise AssertionError(f"o simulador não conhece {metodo} {rota}")


class Ronda(unittest.TestCase):
    def setUp(self):
        self.um, self.dois = Repo(UM), Repo(DOIS)
        self.fabrica = Repo("dono/fabrica")
        GitHubSimulado(self.fabrica, self.um, self.dois)

    def rodar(self, variaveis=LIGADOS, lista=LISTA):
        with contextlib.redirect_stdout(io.StringIO()) as saida:
            self.falhas = ronda.rodar(self.fabrica, lista, variaveis)
        return saida.getvalue()

    def estado(self, repo, numero):
        respostas = repo.respostas(numero)
        self.assertEqual(len(respostas), 1, respostas)
        return re.match(r"<!-- fabrica:pedido (\w+) -->\n", respostas[0])[1]

    def test_quem_tem_escrita_e_aceito_e_o_outro_repo_nao_muda(self):
        self.um.pedir_trabalho(7)
        self.dois.issue(7)
        self.rodar()
        self.assertEqual(self.estado(self.um, 7), "aceito")
        self.assertIn("Aceito", self.um.respostas(7)[0])
        self.assertEqual(self.dois.efeitos, [])
        self.assertEqual(self.fabrica.efeitos, [])

    def test_quem_nao_tem_escrita_e_recusado_com_o_motivo(self):
        self.um.pedir_trabalho(1, quem="fora")
        self.um.pedir_trabalho(2, autor="fora")
        self.rodar()
        self.assertEqual((self.estado(self.um, 1), self.estado(self.um, 2)), ("recusado", "recusado"))
        self.assertIn("quem pôs a etiqueta não tem escrita", self.um.respostas(1)[0])
        self.assertIn("quem abriu a issue não tem escrita", self.um.respostas(2)[0])

    def test_issue_parada_e_recusada_com_o_motivo(self):
        self.um.pedir_trabalho(1).etiquetar(1, "needs-a-human")
        self.rodar()
        self.assertEqual(self.estado(self.um, 1), "recusado")
        self.assertIn("needs-a-human", self.um.respostas(1)[0])

    def test_botao_desligado_nao_toca_o_repo(self):
        for valor in (None, "", "desligada", "sim"):
            self.um.pedir_trabalho(1)
            self.dois.pedir_trabalho(2)
            variaveis = {**LIGADOS, "BOTAO_UM": valor}
            if valor is None:
                del variaveis["BOTAO_UM"]
            self.rodar(variaveis)
            self.assertEqual((self.um.efeitos, self.um.respostas(1)), ([], []), valor)
            self.assertEqual(self.estado(self.dois, 2), "aceito")

    def test_botao_geral_vale_sobre_todos(self):
        self.um.pedir_trabalho(1)
        self.dois.pedir_trabalho(2)
        self.rodar({**LIGADOS, "FABRICA_AGENTES": "desligada"})
        self.assertEqual(self.um.efeitos + self.dois.efeitos, [])

    def test_o_seguinte_fica_na_fila_e_entra_quando_o_primeiro_sai(self):
        self.um.issue(9).issue(3)
        self.um.etiquetar(9, "agent:implement").etiquetar(3, "agent:implement")
        self.rodar()
        self.assertEqual((self.estado(self.um, 9), self.estado(self.um, 3)), ("aceito", "fila"))
        self.assertIn("Na fila", self.um.respostas(3)[0])
        self.um.issues[9]["state"] = "closed"
        self.rodar()
        self.assertEqual((self.estado(self.um, 9), self.estado(self.um, 3)), ("cancelado", "aceito"))

    def test_trabalho_ja_comecado_ocupa_a_vaga(self):
        self.um.issue(1).etiquetar(1, "agent:in-progress")
        self.um.pedir_trabalho(2)
        self.rodar()
        self.assertEqual(self.estado(self.um, 2), "fila")

    def test_as_vagas_vem_da_lista(self):
        for numero in (1, 2, 3):
            self.um.pedir_trabalho(numero)
        self.rodar(lista={UM: {"agente": {"botao": "BOTAO_UM", "vagas": 2}}})
        self.assertEqual([self.estado(self.um, n) for n in (1, 2, 3)], ["aceito", "aceito", "fila"])

    def test_tirar_a_etiqueta_antes_do_comeco_cancela(self):
        self.um.pedir_trabalho(1)
        self.um.pedir_trabalho(2)
        self.rodar()
        self.um.etiquetar(2, "agent:implement", por=False)
        self.um.etiquetar(1, "agent:implement", por=False)
        self.rodar()
        self.assertEqual((self.estado(self.um, 1), self.estado(self.um, 2)), ("cancelado", "cancelado"))
        self.assertEqual([self.um.issues[n]["labels"] for n in (1, 2)], [[], []])

    def test_depois_do_comeco_tirar_a_etiqueta_nao_cancela(self):
        self.um.pedir_trabalho(1)
        self.rodar()
        self.um.etiquetar(1, "agent:in-progress").etiquetar(1, "agent:implement", por=False)
        self.um.etiquetar(1, "agent:in-progress", por=False)
        self.rodar()
        self.assertEqual(self.estado(self.um, 1), "aceito")
        self.assertEqual(self.um.issues[1]["labels"], [])

    def test_repor_e_tirar_a_etiqueta_com_o_trabalho_andando_nao_cancela(self):
        self.um.pedir_trabalho(1)
        self.rodar()
        self.um.etiquetar(1, "agent:in-progress").etiquetar(1, "agent:implement", por=False)
        self.um.etiquetar(1, "agent:implement").etiquetar(1, "agent:implement", por=False)
        self.rodar()
        self.assertEqual(self.estado(self.um, 1), "aceito")
        self.assertEqual(self.um.issues[1]["labels"], [{"name": "agent:in-progress"}])

    def test_quem_ja_foi_aceito_nao_perde_a_vaga_para_pedido_mais_antigo(self):
        self.um.pedir_trabalho(1).etiquetar(1, "needs-a-human")
        self.um.pedir_trabalho(2)
        self.rodar()
        self.um.etiquetar(1, "needs-a-human", por=False)
        self.rodar()
        self.assertEqual((self.estado(self.um, 1), self.estado(self.um, 2)), ("fila", "aceito"))

    def test_cancelar_antes_da_primeira_resposta_nao_comenta(self):
        self.um.pedir_trabalho(1)
        self.um.interromper_apos_gravar()
        with self.assertRaises(Interrompido):
            self.rodar()
        self.um.etiquetar(1, "agent:implement", por=False)
        self.rodar()
        self.assertEqual((self.um.respostas(1), self.um.issues[1]["labels"]), ([], []))

    def test_pedido_repetido_usa_o_mesmo_comentario(self):
        self.um.pedir_trabalho(1)
        self.rodar()
        feitos = len(self.um.efeitos)
        self.rodar()
        self.um.etiquetar(1, "agent:implement")
        self.rodar()
        self.assertEqual(len(self.um.efeitos), feitos)
        self.um.etiquetar(1, "agent:implement", por=False)
        self.rodar()
        self.um.etiquetar(1, "agent:implement")
        self.rodar()
        self.assertEqual(self.estado(self.um, 1), "aceito")

    def test_ronda_que_caiu_no_meio_nao_repete(self):
        for corte in range(4):
            self.um.pedir_trabalho(1)
            self.um.pedir_trabalho(2)
            for _ in range(corte):
                self.um.interromper_apos_gravar()
                with self.assertRaises(Interrompido):
                    self.rodar()
            self.rodar()
            self.assertEqual((self.estado(self.um, 1), self.estado(self.um, 2)), ("aceito", "fila"), corte)

    def test_comentario_de_estranho_nao_vale_como_resposta(self):
        self.um.pedir_trabalho(1)
        falso = {"id": 99, "author_association": "NONE", "body": "<!-- fabrica:pedido aceito -->\nx"}
        self.um.comentarios[1].append(falso)
        self.rodar()
        self.assertEqual(len(self.um.respostas(1)), 2)
        self.assertEqual(self.um.respostas(1)[0], falso["body"])

    def test_falha_num_repo_nao_para_os_outros(self):
        self.um.pedir_trabalho(1)
        self.dois.pedir_trabalho(2)
        self.um._falha = ErroDoGitHub("o GitHub respondeu 500 a issues")
        saida = self.rodar()
        self.assertEqual(self.falhas, 1)
        self.assertIn("::warning::dono/um", saida)
        self.assertEqual(self.estado(self.dois, 2), "aceito")

    def test_autor_que_o_github_nao_acha_e_recusado_sem_parar_os_outros(self):
        def sem_conta(rota, ler=self.um._ler):
            if rota.startswith("collaborators/robo[bot]/"):
                raise ErroDoGitHub(f"o GitHub respondeu 404 a {rota}")
            return ler(rota)

        self.um._ler = sem_conta
        for numero in (1, 2, 3):
            self.um.pedir_trabalho(numero)
        self.um.issues[1]["user"] = {"login": "robo[bot]", "id": 9}
        self.rodar()
        self.assertEqual((self.falhas, len(self.um.respostas(1))), (0, 1))
        self.um.issues[2]["user"] = None
        self.rodar()
        estados = [self.estado(self.um, n) for n in (1, 2, 3)]
        self.assertEqual(estados, ["recusado", "recusado", "aceito"])

    def test_erro_passageiro_ao_ler_a_permissao_nao_recusa(self):
        def fora_do_ar(rota, ler=self.um._ler):
            if rota.startswith("collaborators/"):
                raise ErroDoGitHub(f"o GitHub respondeu 502 a {rota}")
            return ler(rota)

        self.um._ler = fora_do_ar
        self.um.pedir_trabalho(1)
        self.rodar()
        self.assertEqual((self.falhas, self.um.efeitos), (1, []))

    def test_outro_repositorio_pede_so_a_entrada_e_o_botao(self):
        tres = Repo("dono/tres").pedir_trabalho(1)
        GitHubSimulado(self.fabrica, tres)
        self.rodar(
            {"FABRICA_AGENTES": "ligada", "NOVO": "ligada"},
            {"dono/tres": {"agente": {"botao": "NOVO", "vagas": 1}}},
        )
        self.assertEqual(self.estado(tres, 1), "aceito")

    def test_so_um_entra_mesmo_com_tres_pedidos(self):
        for numero in (1, 2, 3):
            self.um.pedir_trabalho(numero)
        self.rodar()
        self.assertEqual([self.estado(self.um, n) for n in (1, 2, 3)], ["aceito", "fila", "fila"])

    def test_botao_geral_so_vale_ligada(self):
        self.um.pedir_trabalho(1)
        for valor in ("", "sim", "desligada"):
            self.rodar({**LIGADOS, "FABRICA_AGENTES": valor})
        self.rodar({"BOTAO_UM": "ligada"})
        self.assertEqual(self.um.efeitos, [])


class Regras(unittest.TestCase):
    def test_comecou_so_conta_a_etiqueta_posta(self):
        def evento(nome, tipo="labeled"):
            return {"event": tipo, "label": {"name": nome}}

        pediu, comecou = evento("agent:implement"), evento("agent:in-progress")
        casos = (
            ([], False),
            ([evento("bug")], False),
            ([pediu], False),
            ([pediu, comecou], True),
            ([comecou, pediu], False),
            ([pediu, comecou, evento("bug")], True),
            ([pediu, comecou, evento("agent:implement", "unlabeled")], True),
            ([pediu, evento("agent:in-progress", "unlabeled")], False),
            ([pediu, evento("agent:in-progress", "assigned")], False),
            ([pediu, evento("agent:in-progress", "milestoned")], False),
        )
        for eventos, esperado in casos:
            self.assertEqual(ronda.comecou(eventos), esperado, eventos)

    def test_escrita_exige_a_mesma_pessoa(self):
        for id_lido, permissao, esperado in (
            (5, "write", True),
            (4, "write", False),
            (6, "write", False),
            (5, "read", False),
        ):
            dado = {"permission": permissao, "user": {"id": id_lido}}
            cliente = SimpleNamespace(pedir=lambda *_, dado=dado: dado)
            self.assertEqual(ronda.escrita(cliente, {"login": "x", "id": 5}), esperado, (id_lido, permissao))

    def test_le_todas_as_paginas_e_ignora_prs(self):
        for total in (99, 100, 201):
            itens = [{"number": n} for n in range(total)]
            lidas = []

            def pedir(_, rota, itens=itens, lidas=lidas):
                pagina = int(rota.rsplit("=", 1)[1])
                lidas.append(pagina)
                return itens[(pagina - 1) * 100 : pagina * 100]

            achadas = ronda.com_marca(SimpleNamespace(pedir=pedir), "x")
            self.assertEqual((len(achadas), lidas), (total, list(range(1, total // 100 + 2))))
        com_pr = SimpleNamespace(pedir=lambda *_: [{"number": 1, "pull_request": {}}, {"number": 2}])
        self.assertEqual(list(ronda.com_marca(com_pr, "x")), [2])


class Comando(unittest.TestCase):
    LIGADO = {"VARIAVEIS": json.dumps(LIGADOS), "GITHUB_REPOSITORY": "dono/fabrica", "FILA_PAT": "pat"}

    def chamar(self, ambiente, falhas=0):
        recebido = []

        def rodar(cliente, repos, variaveis):
            recebido.append((cliente.token, cliente.repositorio, repos, variaveis))
            return falhas

        with (
            mock.patch.object(ronda, "ler_lista", return_value={"repos": LISTA}),
            mock.patch.object(ronda, "rodar", rodar),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            return ronda.main(ambiente), recebido

    def test_sem_nada_ligado_nao_pede_chave(self):
        for ambiente in ({}, {"VARIAVEIS": ""}, {"VARIAVEIS": "{}"}):
            self.assertEqual(self.chamar(ambiente), (0, []))

    def test_ligado_exige_a_chave(self):
        with self.assertRaises(SystemExit):
            self.chamar({**self.LIGADO, "FILA_PAT": ""})

    def test_responde_com_a_chave_e_diz_se_falhou(self):
        ambiente = {**self.LIGADO, "GITHUB_TOKEN": "outra"}
        self.assertEqual(self.chamar(ambiente), (0, [("pat", "dono/fabrica", LISTA, LIGADOS)]))
        self.assertEqual(self.chamar(ambiente, falhas=2)[0], 1)

    def test_o_modulo_roda_como_comando(self):
        raiz = Path(__file__).resolve().parents[2]
        feito = subprocess.run(
            [sys.executable, "-m", "scripts.fabrica.ronda"],
            cwd=raiz,
            env={"PATH": os.environ["PATH"]},
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("nenhum outro", feito.stdout)


class Central(unittest.TestCase):
    def test_o_perpetualminer_esta_na_lista_com_botao_proprio(self):
        agentes = [dados["agente"] for dados in ler_lista()["repos"].values() if "agente" in dados]
        self.assertIn({"botao": "FABRICA_AGENTE_PERPETUALMINER", "vagas": 1}, agentes)
        self.assertEqual(len({a["botao"] for a in agentes}), len(agentes))

    def test_a_ronda_agendada_entrega_os_botoes(self):
        fluxo = Path(__file__).resolve().parents[2] / ".github/workflows/agent-promote-queued.yml"
        texto = fluxo.read_text(encoding="utf-8")
        for trecho in ("VARIAVEIS: ${{ toJSON(vars) }}", "python3 -m scripts.fabrica.ronda"):
            self.assertIn(trecho, texto)


if __name__ == "__main__":
    unittest.main()
