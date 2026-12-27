import logging
import unittest
from unittest.mock import patch

from scripts.posts_x import test_tela_anotar, test_tela_cheia, test_tela_desfazer, test_tela_pagina, test_video_na_tela

CASOS = (test_tela_anotar.NoPC, test_tela_desfazer.LarguraNoPC, test_tela_cheia.NoDedo, test_video_na_tela.NoCelular)


class Lote(unittest.TestSuite):
    def run(self, result, debug=False):
        tela = test_tela_pagina.Tela
        if not test_tela_pagina.sync_playwright or self.countTestCases() != 4:
            return super().run(result, debug)

        with test_tela_pagina.sync_playwright() as motor:
            navegador = motor.webkit.launch()
            individual = False

            def preparar(cls):
                nonlocal individual
                if not individual and (not navegador.is_connected() or navegador.contexts):
                    logging.warning("WebKit desconectado ou contexto restante; seguindo com lançamentos individuais.")
                    individual = True
                    navegador.close()
                if individual:
                    cls.navegador = motor.webkit.launch()
                    cls.addClassCleanup(cls.navegador.close)
                else:
                    cls.navegador = navegador

            try:
                with patch.object(tela, "setUpClass", classmethod(preparar)):
                    return super().run(result, debug)
            finally:
                if not individual:
                    navegador.close()


def load_tests(loader, tests, pattern):
    return Lote(loader.loadTestsFromTestCase(classe) for classe in CASOS)
