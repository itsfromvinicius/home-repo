import contextlib
import io
import json
import unittest
from unittest import mock

from scripts.coletor import guarda, util_ab
from scripts.coletor.test_util import dito, preparar, registro


def lida(uteis, total=120):
    return {"itens": {i: dito(i, util=i in uteis) for i in range(total)}}


class Comparacao(unittest.TestCase):
    def test_concordancia_conhecida(self):
        opus = set(range(30))
        sonnet = set(range(6, 36))
        lidas = {("opus", 1): lida(opus), ("opus", 2): lida(opus), ("sonnet", 1): lida(sonnet), ("sonnet", 2): lida(sonnet)}
        conta = util_ab.comparar(lidas, 120)
        self.assertAlmostEqual(conta["tabela"]["sonnet x opus"]["iguais"], 108 / 120)
        self.assertAlmostEqual(conta["tabela"]["sonnet x opus"]["kappa"], 0.7333333, places=5)
        self.assertEqual((conta["firmes"], conta["achados"]), (30, [24, 24]))
        self.assertEqual(conta["resultado"], "fica o Opus")

    def test_iguais_passa_e_poucos_uteis_e_pouco_dado(self):
        iguais = {(nome, rodada): lida(set(range(20))) for nome in util_ab.MODELOS for rodada in util_ab.RODADAS}
        self.assertTrue(util_ab.comparar(iguais, 120)["resultado"].startswith("Sonnet passa"))
        poucos = {chave: lida(set(range(9))) for chave in iguais}
        self.assertTrue(util_ab.comparar(poucos, 120)["resultado"].startswith("pouco dado"))


class Rodada(unittest.TestCase):
    def test_quatro_chamadas_e_repetir_nao_chama(self):
        persona = preparar(self)
        guarda.acrescentar(persona / "filtrado/2026-12-21.jsonl", [registro(n) for n in range(12)])
        guarda.acrescentar(persona / "filtrado/2026-12-26.jsonl", [registro(99)])
        chamadas = []

        def falso(pasta, dia, pedido, modelo):
            chamadas.append((modelo, pedido))
            util_ab.guarda.trocar(pasta / "gasto.json", json.dumps({dia: 100 * len(chamadas)}))
            return json.dumps({"itens": [dito(n, util="opus" in modelo or n > 3) for n in range(1, 13)]})

        saidas = []
        for so_comparar in (False, True):
            with mock.patch.object(util_ab.modelo, "perguntar", falso), contextlib.redirect_stdout(io.StringIO()) as saida:
                util_ab.rodar(persona, so_comparar)
            saidas.append(saida.getvalue())
        self.assertEqual(len(chamadas), 4)
        self.assertEqual(chamadas[0][1], chamadas[1][1])
        self.assertEqual(chamadas[2][1], chamadas[3][1])
        self.assertNotEqual(chamadas[0][1], chamadas[2][1])
        self.assertEqual(saidas[0], saidas[1])
        self.assertNotIn("item inventado 99", chamadas[0][1])
        self.assertNotIn("item inventado", saidas[0])
        self.assertIn("item inventado", (persona / "util/ab/exemplos.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
