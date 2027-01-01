import json
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from scripts.fabrica import encaminhar, entrada, fila, selecao

REPO = "dono/repo"
DONO = {"login": "dono", "id": 1}
ABERTO = {"number": 923, "state": "open", "state_reason": None}
OUTRO = {"number": 924, "state": "open", "state_reason": None}
MARCAS = {925: ("agent:explore", "wayfinder:task"), 9001: ("agent:explore",)}


def feito(bloqueio, motivo="completed"):
    return {**bloqueio, "state": "closed", "state_reason": motivo}


def pedido(numero, *marcas, chegada="2026-12-28"):
    return fila.Pedido(numero, chegada, frozenset(marcas))


def retidas(resultado):
    return {um.numero: um.saida.motivo for um in resultado.retidas}


class Selecionar(unittest.TestCase):
    def uma(self, bloqueios, *marcas, cabe=True, prontos=frozenset()):
        return selecao.selecionar([pedido(925, *marcas)], {925: bloqueios}, cabe, prontos)

    def test_925_so_libera_com_as_duas_resolucoes(self):
        casos = [
            ([ABERTO, OUTRO], "depende de #923, #924"),
            ([feito(ABERTO), OUTRO], "depende de #924"),
            ([ABERTO, feito(OUTRO)], "depende de #923"),
        ]
        for bloqueios, motivo in casos:
            with self.subTest(motivo=motivo):
                resultado = self.uma(bloqueios)
                self.assertEqual([], resultado.liberadas)
                self.assertEqual({925: motivo}, retidas(resultado))
                self.assertEqual(encaminhar.ESPERAR, resultado.retidas[0].saida.tipo)
        self.assertEqual([925], self.uma([feito(ABERTO), feito(OUTRO)]).liberadas)

    def test_reaberto_volta_a_reter(self):
        reaberto = {**OUTRO, "state_reason": "reopened"}
        self.assertEqual({925: "depende de #924"}, retidas(self.uma([feito(ABERTO), reaberto])))

    def test_fechado_sem_completed_nao_libera(self):
        for motivo in ("not_planned", "duplicate", None):
            with self.subTest(motivo=motivo):
                resultado = self.uma([feito(ABERTO), feito(OUTRO, motivo)])
                self.assertEqual({925: "#924 fechou sem resolução"}, retidas(resultado))
                self.assertEqual(encaminhar.ESPERAR, resultado.retidas[0].saida.tipo)

    def test_leitura_indisponivel_retem_so_a_issue_afetada(self):
        for bloqueios in (None, [{"state": "closed"}], [{"number": 923}]):
            with self.subTest(bloqueios=bloqueios):
                grafo = {925: bloqueios, 926: []}
                resultado = selecao.selecionar([pedido(925), pedido(926)], grafo, True)
                self.assertEqual([926], resultado.liberadas)
                self.assertEqual({925: "não se leu os bloqueios"}, retidas(resultado))
        self.assertEqual([], selecao.selecionar([pedido(925)], {}, True).liberadas)

    def test_estado_desconhecido_nao_conta_como_bloqueador_aberto(self):
        self.assertIsNone(selecao.pendencia(925, [{**ABERTO, "state": "transferred"}]))
        self.assertEqual({925: "não se leu os bloqueios"}, retidas(self.uma([{**ABERTO, "state": "transferred"}])))

    def test_ciclo_retem_e_as_independentes_seguem(self):
        grafo = {
            1: [{"number": 2, "state": "open"}],
            2: [{"number": 3, "state": "closed", "state_reason": "completed"}],
            3: [{"number": 1, "state": "open"}],
            4: [{"number": 4, "state": "closed", "state_reason": "completed"}],
            5: [{"number": 7, "state": "closed", "state_reason": "completed"}],
            6: [{"number": 1, "state": "closed", "state_reason": "completed"}],
        }
        resultado = selecao.selecionar([pedido(n) for n in grafo], grafo, True)
        self.assertEqual([5, 6], resultado.liberadas)
        self.assertEqual({n: "os bloqueios formam um ciclo" for n in (1, 2, 3, 4)}, retidas(resultado))

    def test_ticket_de_mapa_pede_o_mapa_pronto(self):
        marca = "wayfinder:task"
        self.assertEqual({925: "mapa em construção ou de estado desconhecido"}, retidas(self.uma([], marca)))
        self.assertEqual([], selecao.selecionar([pedido(925, marca)], {925: []}, True).liberadas)
        dois = [feito(OUTRO, "duplicate"), feito(ABERTO, "not_planned")]
        self.assertEqual({925: "#923, #924 fechou sem resolução"}, retidas(self.uma(dois)))
        self.assertEqual([925], self.uma([], marca, prontos={925}).liberadas)
        self.assertEqual([925], self.uma([], "bug").liberadas)
        self.assertEqual([], self.uma([ABERTO], marca, prontos={925}).liberadas)

    def test_mapa_pronto_so_libera_o_proprio_ticket(self):
        pedidos = [pedido(n, "wayfinder:task") for n in (925, 9001)]
        self.assertEqual([9001], selecao.selecionar(pedidos, {925: [], 9001: []}, True, {9001}).liberadas)

    def test_bloqueador_ilegivel_nao_derruba_o_lote(self):
        grafo = {923: None, 925: [ABERTO], 9001: []}
        resultado = selecao.selecionar([pedido(925), pedido(9001)], grafo, True)
        self.assertEqual([9001], resultado.liberadas)
        self.assertEqual({925: "depende de #923"}, retidas(resultado))

    def test_sem_teto_nada_libera(self):
        resultado = self.uma([], cabe=False)
        self.assertEqual([], resultado.liberadas)
        self.assertEqual({925: "o teto de execuções acabou"}, retidas(resultado))
        self.assertEqual({925: "depende de #923"}, retidas(self.uma([ABERTO], cabe=False)))

    def test_reservada_e_evento_duplicado_nao_repetem(self):
        resultado = self.uma([], fila.ATIVA)
        self.assertEqual([], resultado.liberadas)
        self.assertEqual({925: "já reservada"}, retidas(resultado))
        self.assertEqual(encaminhar.NADA, resultado.retidas[0].saida.tipo)
        tres = selecao.selecionar([pedido(925), pedido(925), pedido(9001)], {925: [], 9001: []}, True)
        self.assertEqual(([925, 9001], []), tres)

    def test_ordem_de_chegada(self):
        pedidos = [pedido(1, chegada="b"), pedido(3, chegada="a"), pedido(2, chegada="a")]
        self.assertEqual([2, 3, 1], selecao.selecionar(pedidos, {1: [], 2: [], 3: []}, True).liberadas)


class AntesDaReservaEDoModelo(unittest.TestCase):
    def setUp(self):
        self.lidas, self.bloqueios, self.prontos = [], [ABERTO, OUTRO], {925}
        comum = {"state": "open", "title": "t", "body": "", "created_at": "2026-12-28", "user": DONO}
        self.marcadas = [
            {**comum, "number": n, "labels": [{"name": marca} for marca in marcas]} for n, marcas in MARCAS.items()
        ]
        self.gravar = mock.Mock()
        for alvo, nome, troca in (
            (entrada, "gh", self.gh),
            (subprocess, "run", mock.Mock(side_effect=AssertionError("chamada externa"))),
            (Path, "mkdir", mock.Mock()),
            (Path, "write_text", self.gravar),
        ):
            remendo = mock.patch.object(alvo, nome, troca)
            remendo.start()
            self.addCleanup(remendo.stop)

    def gh(self, caminho, *_):
        if caminho.endswith("/permission"):
            return {"permission": "admin", "user": {"id": 1}}
        if "labels=agent:explore" in caminho:
            return [self.selecionadas()]
        if "/git/matching-refs/" in caminho:
            return []
        if "/dependencies/blocked_by" in caminho:
            return [self.bloqueios if "/925/" in caminho else []]
        if "/comments" in caminho:
            return [[]]
        self.lidas.append(int(caminho.rsplit("/", 1)[1]))
        return next(um for um in self.marcadas if um["number"] == self.lidas[-1])

    def selecionadas(self):
        pedidos = [fila.Pedido(um["number"], um["created_at"], fila.etiquetas(um)) for um in self.marcadas]
        grafo = {925: self.bloqueios, 9001: []}
        liberadas = selecao.selecionar(pedidos, grafo, True, self.prontos).liberadas
        return [um for um in self.marcadas if um["number"] in liberadas]

    def lote(self):
        self.lidas.clear()
        entrada.lote({"GITHUB_REPOSITORY": REPO, "GITHUB_OUTPUT": "/dev/null"})
        return [um["number"] for um in json.loads(self.gravar.call_args.args[0])]

    def test_925_entra_no_lote_so_com_o_mapa_pronto_e_as_duas_resolucoes(self):
        casos = [
            ("os dois abertos", [ABERTO, OUTRO], {925}, [9001]),
            ("só a #923 resolvida", [feito(ABERTO), OUTRO], {925}, [9001]),
            ("os dois resolvidos, sem mapa pronto", [feito(ABERTO), feito(OUTRO)], frozenset(), [9001]),
            ("mapa pronto, mas task não é ideia", [feito(ABERTO), feito(OUTRO)], {925}, [9001]),
        ]
        for nome, self.bloqueios, self.prontos, esperado in casos:
            with self.subTest(nome):
                self.assertEqual(esperado, self.lote())
                lidas = sorted(set(self.lidas))
                self.assertEqual([925, 9001] if nome.startswith("mapa pronto") else esperado, lidas)

    def test_o_lote_vem_antes_da_reserva_e_do_modelo(self):
        raiz = Path(__file__).resolve().parents[2]
        fluxo = (raiz / ".github/workflows/agent-etapa.yml").read_text(encoding="utf-8")
        lote = fluxo.index("scripts.fabrica.entrada lote")
        self.assertLess(lote, fluxo.index('scripts.fabrica.estado issue "$n" agent:in-progress'))
        self.assertLess(lote, fluxo.index("\n  explore:\n"))


if __name__ == "__main__":
    unittest.main()
