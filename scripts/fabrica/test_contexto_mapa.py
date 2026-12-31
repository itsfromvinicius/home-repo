import unittest

from scripts.fabrica import contexto_mapa as mapa


class Contexto(unittest.TestCase):
    def test_so_prototipo_pede_escolha_no_navegador(self):
        self.assertEqual(mapa.rodape("benchmark", "url"), "\n\n[Medição completa](url)")
        self.assertEqual(mapa.rodape("research", "url"), "\n\n[Pesquisa completa](url)")
        self.assertIn("Aguardo sua escolha.", mapa.rodape("prototype", "url"))

    def test_ordem_das_chaves_nao_invalida_reserva_mas_edicao_do_mapa_sim(self):
        pedido = dict(number=7, body="Pedido", mapa=dict(number=2, body="Mapa"))
        releitura = dict(mapa=dict(body="Mapa", number=2), body="Pedido", number=7)
        inicial = mapa.versoes_do_lote([pedido])
        self.assertEqual(mapa.versoes_do_lote([releitura]), inicial)
        releitura["mapa"]["body"] = "Novo mapa"
        atual = mapa.versoes_do_lote([releitura])
        self.assertEqual(atual[7], inicial[7])
        self.assertNotEqual(atual["mapa:7"], inicial["mapa:7"])

    def test_so_anexa_o_pai_exato_marcado_como_mapa(self):
        prefixo = "https://api.github.com/repos/org/repo/issues/"
        filha = dict(parent_issue_url=prefixo + "2")
        for numero, marca in ((1, "map"), (3, "map"), (2, "benchmark"), (2, "research"), (2, "map")):
            with self.subTest(numero=numero, marca=marca):
                pai = dict(
                    number=numero, url=prefixo + str(numero), body="Mapa", labels=[dict(name="wayfinder:" + marca)]
                )
                pedido = {}
                mapa.incluir_mapa("org/repo", filha, pedido, lambda rota, pai=pai: pai)
                esperado = {"mapa": dict(number=2, body="Mapa")} if (numero, marca) == (2, "map") else {}
                self.assertEqual(pedido, esperado)
