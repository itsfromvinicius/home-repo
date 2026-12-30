import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from pathlib import Path
from unittest.mock import patch

from scripts.fabrica import cota_etapa, entrada, estado, repasse


class GitHubFalso:
    repositorio = "exemplo/projeto"
    autor = 42
    sha = "a" * 40
    livre_agora = True
    entregue_antes = False
    cair = None
    marcas_apos_retirar = None

    def __init__(self, etapa="agent:explore"):
        self.etapa = etapa
        self.trava = threading.Lock()
        self.marcas = {etapa + "-queued"}
        self.issue = {"state": "open", "number": 7, "user": {"id": 9}, "body": "analisar protótipo"}
        _, texto = cota_etapa.aviso(None, cota_etapa.Recusa(etapa, 900, "url"), 100)
        self.comentarios = [{"id": 81, "user": {"id": self.autor}, "body": texto}]
        self.mudancas = []
        self.paginas = {}
        self.consultadas = []

    @contextmanager
    def reserva_etapa(self, grupo):
        if grupo != "fabrica-reserva-etapa":
            raise AssertionError(grupo)
        with self.trava:
            yield

    def issues_com(self, marca):
        return {7: self.issue} if marca in self.marcas else {}

    def todas(self, caminho):
        if caminho != "issues/7/comments":
            raise AssertionError(caminho)
        return self.comentarios

    def ler_issue(self, numero):
        if self.issue["user"]["id"] == 9:
            return {"number": numero, "body": self.issue["body"]}
        return None

    def livre(self, numero):
        return self.livre_agora

    def entregue(self, numero):
        return self.entregue_antes

    def ponta(self):
        return self.sha

    def execucoes(self, caminho):
        pagina = int(caminho.split("=")[-1])
        if "agent-research.yml" not in caminho:
            return {"workflow_runs": []}
        self.consultadas.append(pagina)
        return {"workflow_runs": [{"status": fase} for fase in self.paginas.get(pagina, [])]}

    def pedir(self, metodo, caminho, dados=None):
        if not self.trava.locked():
            raise AssertionError("fora da reserva")
        if caminho.startswith("actions/workflows/"):
            return self.execucoes(caminho)
        if metodo == "GET" and caminho == "issues/7":
            return {**self.issue, "labels": [{"name": m} for m in self.marcas]}
        if metodo == "POST" and caminho == "issues/7/labels":
            self.marcas.update(dados["labels"])
        elif metodo == "DELETE" and caminho == "issues/7/labels/" + self.etapa + "-queued":
            self.marcas.remove(self.etapa + "-queued")
            if self.marcas_apos_retirar is not None:
                self.marcas = self.marcas_apos_retirar
        else:
            raise AssertionError((metodo, caminho))
        self.mudancas.append(metodo)
        if self.cair == metodo:
            raise ConnectionError(metodo)
        return None


class Repasse(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.arquivo = Path(pasta.name, "diario.db")
        self.gh = GitHubFalso()

    def rodar(self):
        return repasse.ciclo(self.gh, self.arquivo, ligado=True)

    def salvo(self):
        with closing(sqlite3.connect(self.arquivo)) as banco:
            return repasse.diario(banco, self.gh.repositorio)

    def test_desligado_nao_consulta_nem_grava(self):
        self.assertIsNone(repasse.ciclo(None, self.arquivo))
        self.assertIsNone(repasse.ciclo(None, self.arquivo, ligado="false"))
        self.assertIsNone(repasse.ciclo(github=None, arquivo=self.arquivo, ligado=1))
        self.assertFalse(self.arquivo.exists())

    def test_dois_disparos_um_dono_e_promotor_nao_retoma(self):
        with ThreadPoolExecutor(2) as pool:
            tarefas = [pool.submit(self.rodar) for _ in range(2)]
            respostas = [t.result() for t in tarefas]
        self.assertEqual(respostas.count(None), 1)
        pedido = self.gh.ler_issue(7)
        esperado = repasse.Reserva(
            "exemplo/projeto", 7, "agent:explore", 81, "a" * 40, entrada.versao(pedido), "reservada"
        )
        self.assertIn(esperado, respostas)
        self.assertEqual(self.salvo(), [esperado])
        with self.gh.reserva_etapa(repasse.GRUPO):
            cota_etapa.retomar(self.gh, self.gh, [7], cota_etapa.Relogio(1000, 42))
        self.assertEqual(self.gh.marcas, {"agent:repasse", "agent:in-progress"})
        self.assertEqual(self.gh.mudancas, ["POST", "DELETE"])

    def test_pesquisa_e_recibo_autenticado_mais_recente(self):
        self.gh = GitHubFalso("agent:research")
        self.gh.comentarios.append({**self.gh.comentarios[0], "id": 82})
        self.gh.comentarios.append({"user": {"id": 99}, "body": entrada.AVISO})
        reserva = self.rodar()
        self.assertEqual((reserva.etapa, reserva.recibo), ("agent:research", 82))

    def test_recusa_emissor_abaixo_e_acima_do_id_autorizado(self):
        for emissor in (self.gh.autor - 1, self.gh.autor + 1):
            with self.subTest(emissor=emissor):
                self.arquivo = self.arquivo.with_name(str(emissor))
                self.gh = GitHubFalso()
                autentico = self.gh.comentarios[0]
                falso = {**autentico, "id": 82, "user": {"id": emissor}}
                self.gh.comentarios = [falso]
                self.assertIsNone(self.rodar())
                self.assertEqual((self.gh.mudancas, self.salvo()), ([], []))
                self.gh.comentarios.insert(0, autentico)
                reserva = self.rodar()
                self.assertIsNotNone(reserva)
                self.assertEqual(reserva.recibo, 81)

    def test_sem_posse_para_pedido_inseguro_ou_indisponivel(self):
        for caso in ("autor", "recibo", "antigo", "fechada", "pr", "dependencia", "entrega", "sha"):
            with self.subTest(caso=caso):
                self.gh = g = GitHubFalso()
                if caso == "autor":
                    g.issue["user"]["id"] = 0
                if caso == "recibo":
                    g.comentarios[0]["user"]["id"] = 0
                if caso == "antigo":
                    g.comentarios.append({"user": {"id": 42}, "body": entrada.AVISO})
                if caso == "fechada":
                    g.issue["state"] = "closed"
                if caso == "pr":
                    g.issue["pull_request"] = {}
                g.livre_agora = caso != "dependencia"
                g.entregue_antes = caso == "entrega"
                g.sha = "123" if caso == "sha" else g.sha
                self.assertIsNone(self.rodar())
                self.assertEqual((g.mudancas, self.salvo()), ([], []))

    def test_execucoes_pagina_cheia_nao_pula_a_proxima_e_99_encerram(self):
        self.gh.paginas = {1: ["completed"] * 100, 2: ["queued"]}
        self.assertIsNone(self.rodar())
        self.assertEqual(self.gh.consultadas, [1, 2])
        self.assertEqual(self.salvo(), [])
        self.gh.consultadas.clear()
        self.gh.paginas[2] = ["completed"] * 99
        self.assertEqual(self.rodar().fase, "reservada")
        self.assertEqual(self.gh.consultadas, [1, 2])

    def test_execucao_sem_estado_confirmado_bloqueia(self):
        self.gh.paginas = {1: [""]}
        self.assertIsNone(self.rodar())
        self.assertEqual(self.gh.mudancas, [])

    def test_recusa_sonda_parada_ou_posse_de_outro(self):
        for marca in (cota_etapa.SONDA, estado.BLOQUEIO, estado.PESSOA, estado.ATIVA, repasse.POSSE, "agent:implement"):
            with self.subTest(marca=marca):
                self.gh = GitHubFalso()
                self.gh.marcas.add(marca)
                self.assertIsNone(self.rodar())
                self.assertEqual(self.gh.mudancas, [])

    def test_sha_muda_durante_a_reserva(self):
        with patch.object(self.gh, "ponta", side_effect=["a" * 40, "a" * 40, "0" * 40]):
            self.assertIsNone(self.rodar())
        self.assertEqual(self.salvo()[0].fase, "reconciliar")
        self.assertEqual(self.salvo()[0].sha, "a" * 40)
        self.assertIsNone(self.rodar())

    def test_confirmacao_recusa_sha_anterior_e_posterior_ao_reservado(self):
        for ponta in ("9" * 40, "b" * 40):
            with self.subTest(ponta=ponta):
                self.arquivo = self.arquivo.with_name(ponta)
                self.gh = GitHubFalso()
                original = self.gh.sha
                with patch.object(self.gh, "ponta", side_effect=[original, original, ponta]):
                    self.assertIsNone(self.rodar())
                self.assertEqual(self.gh.mudancas, ["POST", "DELETE"])
                (registro,) = self.salvo()
                self.assertEqual((registro.fase, registro.sha), ("reconciliar", original))

    def test_leitura_falha_nao_equivale_a_fila_livre(self):
        with patch.object(self.gh, "pedir", side_effect=ConnectionError), self.assertRaises(ConnectionError):
            self.rodar()
        self.assertEqual(self.salvo(), [])
        self.assertEqual(self.gh.mudancas, [])

    def test_confirmacao_exige_as_duas_marcas_e_nenhuma_parada(self):
        for caso, marcas in (("sem-posse", {estado.ATIVA}), ("parou", {estado.ATIVA, repasse.POSSE, estado.PESSOA})):
            with self.subTest(caso=caso):
                self.arquivo = self.arquivo.with_name(caso)
                self.gh = GitHubFalso()
                self.gh.marcas_apos_retirar = marcas
                self.assertIsNone(self.rodar())
                self.assertEqual(self.salvo()[0].fase, "reconciliar")

    def test_queda_depois_de_cada_escrita_remota(self):
        for metodo in ("POST", "DELETE"):
            with self.subTest(metodo=metodo):
                self.arquivo = self.arquivo.with_name(metodo)
                self.gh = GitHubFalso()
                self.gh.cair = metodo
                with self.assertRaises(ConnectionError):
                    self.rodar()
                self.assertEqual(self.salvo()[0].fase, "intencao")
                self.gh.cair = None
                self.assertEqual(self.rodar().fase, "reservada")
                self.assertIsNone(self.rodar())
                self.assertEqual(self.gh.mudancas, ["POST", "DELETE"])

    def interromper(self, fase):
        gravar = repasse.registrar

        def cair(banco, reserva):
            gravar(banco, reserva)
            if reserva.fase == fase:
                raise ConnectionError(fase)

        with patch.object(repasse, "registrar", cair), self.assertRaises(ConnectionError):
            self.rodar()

    def test_queda_apos_diario_e_apos_confirmacao(self):
        self.interromper("intencao")
        self.assertEqual(self.gh.mudancas, [])
        self.interromper("reservada")
        self.assertIsNone(self.rodar())
        self.assertEqual(self.salvo()[0].fase, "reservada")
        self.assertEqual(self.gh.mudancas, ["POST", "DELETE"])

    def test_retomada_nao_toca_em_fila_removida_ou_com_outro_dono(self):
        espera = "agent:explore-queued"
        for i, marcas in enumerate((set(), {espera, estado.ATIVA}, {espera, estado.PESSOA}, {espera, repasse.POSSE})):
            with self.subTest(marcas=marcas):
                self.arquivo = self.arquivo.with_name(str(i))
                self.gh = GitHubFalso()
                self.interromper("intencao")
                self.gh.marcas = marcas
                self.assertIsNone(self.rodar())
                self.assertEqual(self.gh.mudancas, [])
                self.assertEqual(self.salvo()[0].fase, "reconciliar")

    def test_retomada_exige_issue_ainda_aberta(self):
        for estado_issue in ("closed", "unknown"):
            with self.subTest(estado_issue=estado_issue):
                self.arquivo = self.arquivo.with_name(estado_issue)
                self.gh = GitHubFalso()
                self.interromper("intencao")
                self.gh.issue["state"] = estado_issue
                self.assertIsNone(self.rodar())
                self.assertEqual(self.gh.mudancas, [])

    def test_retomada_nao_rouba_do_claude_nem_aceita_mudancas(self):
        for caso in ("sha", "pedido", "recibo", "claude"):
            with self.subTest(caso=caso):
                self.arquivo = self.arquivo.with_name(caso)
                self.gh = GitHubFalso()
                self.interromper("intencao")
                if caso == "sha":
                    self.gh.sha = "0" * 40
                if caso == "pedido":
                    self.gh.issue["body"] = "outro pedido"
                if caso == "recibo":
                    self.gh.comentarios[0]["id"] = 93
                if caso == "claude":
                    self.gh.marcas = {estado.ATIVA}
                self.assertIsNone(self.rodar())
                self.assertEqual(self.salvo()[0].fase, "reconciliar")
                self.assertEqual(self.gh.mudancas, [])
