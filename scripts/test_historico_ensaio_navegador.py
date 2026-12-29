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

    def test_voltar_e_as_teclas_nao_votam_e_devolvem_a_mesma_pergunta(self):
        self.tela.get_by_role("button", name="Depois").click()
        self.tela.wait_for_timeout(500)
        pergunta = self.tela.locator("#slide h1").text_content()
        sair = {
            "botão": self.tela.locator("#historico-voltar").click,
            "Esc": lambda: self.tela.keyboard.press("Escape"),
        }
        for nome, voltar in sair.items():
            with self.subTest(sair=nome):
                self.abrir()
                self.assertEqual(self.tela.evaluate("document.activeElement.id"), "historico-voltar")
                self.tela.evaluate("document.activeElement.blur()")
                for tecla in ("1", "Enter", "ArrowRight", "a"):
                    self.tela.keyboard.press(tecla)
                self.tela.wait_for_timeout(500)
                self.assertFalse(self.tela.locator("#slide").is_visible())
                voltar()
                self.assertFalse(self.tela.locator("#historico").is_visible())
                self.assertEqual(self.tela.locator("#slide h1").text_content(), pergunta)
                self.assertEqual(self.tela.get_attribute("#anotar", "aria-pressed"), "false")
        self.assertEqual([r["resposta"] for r in self.respostas()], [None, None, None])

    def test_a_busca_acha_o_mapa_antigo_e_cabe_na_tela(self):
        self.abrir()
        self.tela.locator("#historico-busca").press_sequentially("973")
        self.tela.get_by_text("1 item", exact=True).wait_for(timeout=ESPERA_MS)
        self.assertIn("Mapa #921", self.tela.locator("#historico li").inner_text())
        self.assertLessEqual(self.tela.evaluate("document.documentElement.scrollWidth"), 390)


if __name__ == "__main__":
    unittest.main()
