import io
import logging
import os
from contextlib import redirect_stdout
from unittest import TestCase, main, mock

from scripts.fabrica import destravar, espera, estado, fila
from scripts.fabrica.test_destravar import HEAD, NOVO
from scripts.fabrica.test_espera_conserto import Consertos
from scripts.fabrica.test_motivo import OUTRA, Caso, pr
from scripts.freios.github_api import ErroDoGitHub


class Lidos:
    repositorio = "dono/repo"

    def __init__(self, item, pedido=None):
        self.respostas = {"issues/12": item, "pulls/12": pedido}

    def pedir(self, metodo, rota):
        if self.respostas[rota] is None:
            raise ErroDoGitHub("o GitHub respondeu 404")
        return self.respostas[rota]


class Situacao(TestCase):
    def test_pr_issue_e_numero_que_nao_se_le(self):
        marcada = {"pull_request": {}, "state": "open"}
        for item, pedido, so_pr, esperado in (
            (marcada, pr(), True, espera.ABERTA),
            (marcada, pr(state="closed"), True, espera.FECHOU),
            (marcada, pr(state="closed", merged=True), True, espera.ENTROU),
            (marcada, pr(base="outra"), True, None),
            (marcada, pr(base="outra"), False, espera.ABERTA),
            ({"state": "open"}, None, True, None),
            ({"state": "open"}, None, False, espera.ABERTA),
            ({"state": "closed", "state_reason": "completed"}, None, False, espera.ENTROU),
            ({"state": "closed", "state_reason": "not_planned"}, None, False, espera.FECHOU),
        ):
            with self.subTest(item=item, pedido=pedido, so_pr=so_pr):
                self.assertEqual(esperado, espera.situacao(Lidos(item, pedido), 12, so_pr=so_pr))
        with self.assertLogs(level=logging.WARNING):
            self.assertIsNone(espera.situacao(Lidos(None), 12))


class SoFaltaAProva(TestCase):
    def test_conserto_aberto_que_so_deve_a_prova_ja_entrou(self):
        for mesclada, declarado, esperado in (
            ("2026-12-31T04:00:00Z", "Entrega: falta só a prova", espera.ENTROU),
            ("2026-12-31T04:00:00Z", "Entrega: parcial", espera.ABERTA),
            (None, "Entrega: falta só a prova", espera.ABERTA),
        ):
            with self.subTest(mesclada=mesclada, declarado=declarado):
                api = Consertos(False, "agent-implement-pr.yml")
                api.nova("conserto", [])
                api.refs_mesclada, api.declarado = mesclada, declarado
                self.assertEqual(esperado, espera.situacao(api, 100))


class Possivel(TestCase):
    def test_so_espera_outro_item_que_entrou_ou_segue_aberto(self):
        marcada = {"pull_request": {}, "state": "open"}
        for pedido, parada, esperada, vale in (
            (pr(), 7, 12, True),
            (pr(state="closed", merged=True), 7, 12, True),
            (pr(state="closed"), 7, 12, False),
            (pr(), 12, 12, False),
            (pr(), 7, None, False),
        ):
            with self.subTest(pedido=pedido, parada=parada, esperada=esperada):
                alvo = destravar.Parada(parada, frozenset(), estado.ATIVA, "", "")
                self.assertIs(vale, espera.possivel(Lidos(marcada, pedido), alvo, esperada, so_pr=True))


class Conferencia(Caso):
    def conferir(self):
        with redirect_stdout(io.StringIO()):
            return espera.conferir(self.contexto(), 7, "cabeçalho\n")

    def esperando(self, da_pr=False):
        self.parar_com(OUTRA, da_pr, pr())
        self.escolher()

    def test_quem_nao_espera_segue_para_o_diagnostico(self):
        self.parar_com("")
        self.assertFalse(self.conferir())
        self.esperando()
        self.api.marcas = []
        self.assertFalse(self.conferir())

    def test_retomada_a_mao_encerra_a_espera(self):
        self.esperando()
        self.api.eventos.append(self.api.marcado(self.agora.replace(hour=23), numero=102))
        self.assertFalse(self.conferir())

    def test_aberta_segura_e_fechada_devolve_ao_diagnostico(self):
        self.esperando()
        self.assertTrue(self.conferir())
        self.assertEqual([estado.ATIVA], self.api.marcas)
        self.outra_pr(state="closed")
        self.assertFalse(self.conferir())
        self.assertTrue(self.recibos()[-1].achado.travada)

    def test_entrou_retoma_sem_travar_com_o_cabecalho(self):
        self.esperando()
        self.outra_pr(state="closed", merged=True)
        self.assertTrue(self.conferir())
        self.assertEqual([fila.ESPERA], self.api.marcas)
        self.assertFalse(self.recibos()[-1].achado.travada)
        self.assertIn("cabeçalho\nO #12 entrou", self.textos())

    def test_entrou_le_a_execucao_na_fabrica_e_a_parada_no_repo_de_trabalho(self):
        self.esperando()
        self.outra_pr(state="closed", merged=True)
        fabrica = mock.Mock()
        fabrica.pedir.return_value = self.api.execucao
        self.api.em = mock.Mock(return_value=fabrica)
        with mock.patch.dict(os.environ, FABRICA_REPO="dono/fabrica"):
            self.assertTrue(self.conferir())
        self.assertEqual([mock.call("GET", "actions/runs/55")], fabrica.pedir.call_args_list)
        self.assertEqual([fila.ESPERA], self.api.marcas)

    def test_ramo_que_mudou_durante_a_espera_fica_para_o_laco(self):
        self.esperando(True)
        self.api.head = NOVO
        self.outra_pr(state="closed", merged=True)
        self.assertTrue(self.conferir())
        self.assertEqual([], self.api.marcas)
        self.assertEqual(HEAD, self.recibos()[-1].head)


if __name__ == "__main__":
    main()
