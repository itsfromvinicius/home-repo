import unittest

from scripts.fabrica import contexto_mapa, passo_do_mapa as passo

LINK = "https://github.com/org/repo/issues/{n}#issuecomment-{n}0"
ANTIGA = "\n\n- Decisão antiga. [Resposta](" + LINK.format(n=9) + ")"
CORPO = "## Destination\nPainel.\n\n## Decisions so far" + ANTIGA + "\n"


class DecisoesDoMapa(unittest.TestCase):
    def setUp(self):
        self.selo = contexto_mapa.versoes_do_lote([dict(number=2, mapa=dict(number=1, body=CORPO))])["mapa:2"]

    def com_as_da_fabrica(self, corpo):
        for n in (2, 3):
            corpo = passo.decisao(corpo, (LINK.format(n=n), f"Achado {n}.", None))
        return corpo

    def inalterado(self, corpo):
        return contexto_mapa.mapa_inalterado(dict(number=1, body=corpo), self.selo)

    def test_decisoes_gravadas_pela_fabrica_nao_mudam_o_mapa(self):
        self.assertTrue(self.inalterado(CORPO))
        self.assertTrue(self.inalterado(self.com_as_da_fabrica(CORPO)))

    def test_decisao_anterior_reescrita_ou_apagada_muda_o_mapa(self):
        for corpo in (CORPO.replace("antiga", "reescrita"), CORPO.replace(ANTIGA, "")):
            with self.subTest(corpo=corpo):
                self.assertFalse(self.inalterado(corpo))
                self.assertFalse(self.inalterado(self.com_as_da_fabrica(corpo)))
