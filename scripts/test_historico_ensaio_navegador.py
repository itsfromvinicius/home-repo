import os
import unittest
from unittest import mock

from scripts.test_decisoes_ensaio import EnsaioCase

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

ESPERA_MS = 15000
NAVEGADORES = os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or os.path.expanduser("~/.cache/ms-playwright")


@unittest.skipUnless(sync_playwright and os.path.isdir(NAVEGADORES), "playwright não está instalado")
class HistoricoNaTela(EnsaioCase):
    def setUp(self):
        super().setUp()
        ambiente = mock.patch.dict(os.environ, PLAYWRIGHT_BROWSERS_PATH=NAVEGADORES)
        ambiente.start()
        self.addCleanup(ambiente.stop)
        motor = sync_playwright().start()
        self.addCleanup(motor.stop)
        navegador = motor.chromium.launch()
        self.addCleanup(navegador.close)
        self.tela = navegador.new_page(viewport=dict(width=390, height=844))
        self.tela.goto(self.casa)
        self.tela.locator("#slide h1").wait_for(timeout=ESPERA_MS)
        self.tela.wait_for_timeout(500)

    def abrir(self):
        self.tela.locator("#abrir-historico").click()
        self.tela.locator("#historico li").first.wait_for(timeout=ESPERA_MS)

    def test_depois_de_responder_o_topo_cabe_e_mostra_o_recibo(self):
        self.tela.locator('[data-tecla="1"]').click()
        self.tela.locator("#trocar").wait_for(timeout=ESPERA_MS)
        for largura in (390, 560, 561):
            with self.subTest(largura=largura):
                self.tela.set_viewport_size(dict(width=largura, height=844))
                self.assertLessEqual(self.tela.evaluate("document.documentElement.scrollWidth"), largura)
                self.assertGreater(self.tela.locator("#guardado").bounding_box()["width"], 90)


if __name__ == "__main__":
    unittest.main()
