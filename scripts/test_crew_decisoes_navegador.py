import os
import socket
import threading
import unittest
from unittest import mock

from scripts.test_crew_decisoes import DecisoesCase

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

ESPERA_MS = 15000
NAVEGADORES = os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or os.path.expanduser("~/.cache/ms-playwright")
MOTIVO_COM_LINK = "Veja https://github.com/itsfromvinicius/home-repo/issues/1222#issuecomment-8211201015"
MEDIR_OPCOES = """() => ({
    pagina: document.documentElement.scrollWidth,
    botoes: [...document.querySelectorAll('.opcao')].map((botao) => {
        const caixa = botao.getBoundingClientRect();
        return { esquerda: caixa.left, direita: caixa.right, caixa: botao.clientWidth, conteudo: botao.scrollWidth };
    }),
})"""
CAMPO_DA_CONVERSA = (
    "document.body.insertAdjacentHTML('beforeend', '<div class=\"cv-casa\"><textarea id=\"fala\"></textarea></div>')"
)


@unittest.skipUnless(sync_playwright and os.path.isdir(NAVEGADORES), "playwright não está instalado")
class TeclasDuranteATroca(DecisoesCase):
    def setUp(self):
        super().setUp()
        with socket.socket() as livre:
            livre.bind(("127.0.0.1", 0))
            porta = livre.getsockname()[1]
        casa = "http://127.0.0.1:%d" % porta
        servidor = self.crew.module("crew_decisoes_servidor").montar(porta, [casa])
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.shutdown)
        self.primeira, self.segunda = self.perguntar("Primeira?"), self.perguntar("Segunda?")
        ambiente = mock.patch.dict(os.environ, PLAYWRIGHT_BROWSERS_PATH=NAVEGADORES)
        ambiente.start()
        self.addCleanup(ambiente.stop)
        motor = sync_playwright().start()
        self.addCleanup(motor.stop)
        navegador = motor.chromium.launch()
        self.addCleanup(navegador.close)
        self.tela = navegador.new_page(viewport=dict(width=1280, height=800))
        self.tela.goto(casa)
        self.tela.get_by_role("heading", name="Primeira?").wait_for(timeout=ESPERA_MS)
        self.tela.wait_for_timeout(500)

    def sair_da_lista(self):
        self.mudar(self.primeira, status="closed", reason="o agente fechou")
        for _ in range(2):
            with self.tela.expect_response("**/api/lista", timeout=ESPERA_MS):
                pass
        self.tela.wait_for_timeout(500)

    def segue_sem_voto(self):
        self.tela.get_by_role("heading", name="Segunda?").wait_for(timeout=ESPERA_MS)
        self.assertEqual(self.crew.decisions()[self.segunda]["status"], "open")

    def test_a_nota_termina_inteira_e_nada_vota(self):
        self.tela.keyboard.press("a")
        self.tela.locator("#slide h1").click()
        self.tela.keyboard.type("quero trocar ")
        self.sair_da_lista()
        self.tela.keyboard.type("a capa 1 vez so")
        self.assertEqual(self.tela.input_value("#nota-texto"), "quero trocar a capa 1 vez so")
        with self.tela.expect_response("**/api/anotar", timeout=ESPERA_MS):
            self.tela.locator("#nota-pronto").click()
        self.segue_sem_voto()
        [nota] = self.crew.module("crew_notas").ler().values()
        self.assertEqual((nota["decisao"], nota["texto"]), (self.primeira, "quero trocar a capa 1 vez so"))

    def test_com_a_nota_aberta_e_o_foco_fora_dela_nenhuma_tecla_vale(self):
        self.tela.keyboard.press("a")
        self.tela.locator("#slide h1").click()
        self.tela.evaluate("document.activeElement.blur()")
        self.tela.keyboard.type("a12")
        self.tela.wait_for_timeout(500)
        self.assertEqual(
            (self.tela.locator("#nota").is_visible(), self.tela.get_attribute("#anotar", "aria-pressed")),
            (True, "true"),
        )
        self.assertEqual(self.crew.decisions()[self.primeira]["status"], "open")

    def test_a_resposta_escrita_nao_vai_para_a_pergunta_seguinte(self):
        self.tela.get_by_role("button", name="Escrever").click()
        self.tela.keyboard.type("so a primeira")
        self.sair_da_lista()
        self.tela.keyboard.type(" 1")
        self.assertEqual(self.tela.input_value("#folha-corpo textarea"), "so a primeira 1")
        with self.tela.expect_response("**/api/responder", timeout=ESPERA_MS):
            self.tela.locator("#folha-enviar").click()
        self.tela.locator("#folha-fechar").click()
        self.segue_sem_voto()

    def test_a_troca_nao_tira_o_foco_da_conversa(self):
        self.tela.evaluate(CAMPO_DA_CONVERSA)
        self.tela.locator("#fala").click()
        self.tela.keyboard.type("oi ")
        self.sair_da_lista()
        self.tela.keyboard.type("1 dia")
        self.assertEqual(self.tela.input_value("#fala"), "oi 1 dia")
        self.segue_sem_voto()

    def test_logo_depois_da_troca_a_tecla_nao_vale(self):
        self.tela.evaluate("""() => new MutationObserver((_, eu) => {
            if (!document.querySelector('#slide h1')?.textContent.includes('Segunda')) return;
            eu.disconnect();
            document.body.dispatchEvent(new KeyboardEvent('keydown', { key: 'a', bubbles: true }));
        }).observe(document.querySelector('#slide'), { childList: true })""")
        self.sair_da_lista()
        self.assertEqual(self.tela.get_attribute("#anotar", "aria-pressed"), "false")
        self.tela.keyboard.press("a")
        self.assertEqual(self.tela.get_attribute("#anotar", "aria-pressed"), "true")


@unittest.skipUnless(sync_playwright and os.path.isdir(NAVEGADORES), "playwright não está instalado")
class LinkCompridoNoMotivo(DecisoesCase):
    def setUp(self):
        super().setUp()
        with socket.socket() as livre:
            livre.bind(("127.0.0.1", 0))
            porta = livre.getsockname()[1]
        self.casa = "http://127.0.0.1:%d" % porta
        servidor = self.crew.module("crew_decisoes_servidor").montar(porta, [self.casa])
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.shutdown)
        self.perguntar(motivo=MOTIVO_COM_LINK)
        ambiente = mock.patch.dict(os.environ, PLAYWRIGHT_BROWSERS_PATH=NAVEGADORES)
        ambiente.start()
        self.addCleanup(ambiente.stop)
        motor = sync_playwright().start()
        self.addCleanup(motor.stop)
        self.navegador = motor.webkit.launch()
        self.addCleanup(self.navegador.close)

    def test_a_pagina_cabe_na_tela_e_os_botoes_ficam_inteiros(self):
        for largura, altura, celular in ((320, 640, True), (390, 844, True), (1366, 768, False)):
            with self.subTest(largura=largura):
                tela = self.navegador.new_page(
                    viewport=dict(width=largura, height=altura), is_mobile=celular, has_touch=celular
                )
                tela.goto(self.casa)
                tela.get_by_role("heading", name="Seguimos?").wait_for(timeout=ESPERA_MS)
                tela.evaluate("document.fonts.ready")
                medidas = tela.evaluate(MEDIR_OPCOES)
                self.assertLessEqual(medidas["pagina"], largura)
                self.assertEqual(len(medidas["botoes"]), 2)
                for botao in medidas["botoes"]:
                    self.assertGreaterEqual(botao["esquerda"], 0)
                    self.assertLessEqual(botao["direita"], largura)
                    self.assertLessEqual(botao["conteudo"], botao["caixa"])
                tela.close()


if __name__ == "__main__":
    unittest.main()
