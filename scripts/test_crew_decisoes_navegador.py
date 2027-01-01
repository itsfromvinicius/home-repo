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
PERGUNTA_LONGA = "O que fazer com a issue que precisa de conversa?"
MEDIR_OPCOES = """() => ({
    pagina: document.documentElement.scrollWidth,
    topo: document.querySelector('.opcoes').getBoundingClientRect().top,
    ferramentas: document.querySelector('.ferramentas')?.getBoundingClientRect().bottom ?? 0,
    botoes: [...document.querySelectorAll('.opcao')].map((botao) => {
        const caixa = botao.getBoundingClientRect();
        return {
            esquerda: caixa.left,
            direita: caixa.right,
            largura_visivel: botao.clientWidth,
            largura_do_conteudo: botao.scrollWidth,
        };
    }),
})"""
MOTIVO_COMUM = "mantém compatibilidade e responsabilidade"
PALAVRAS_PARTIDAS = """() => {
    const nos = document.createTreeWalker(document.querySelector('.motivo'), NodeFilter.SHOW_TEXT);
    const partidas = [];
    while (nos.nextNode()) {
        const texto = nos.currentNode;
        for (const palavra of texto.textContent.matchAll(/\\S+/g)) {
            const trecho = document.createRange();
            trecho.setStart(texto, palavra.index);
            trecho.setEnd(texto, palavra.index + palavra[0].length);
            if (trecho.getClientRects().length > 1) partidas.push(palavra[0]);
        }
    }
    return partidas;
}"""
CAMPO_DA_CONVERSA = (
    "document.body.insertAdjacentHTML('beforeend', '<div class=\"cv-casa\"><textarea id=\"fala\"></textarea></div>')"
)


@unittest.skipUnless(sync_playwright and os.path.isdir(NAVEGADORES), "playwright não está instalado")
class NavegadorCase(DecisoesCase):
    motor = "chromium"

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
        ambiente = mock.patch.dict(os.environ, PLAYWRIGHT_BROWSERS_PATH=NAVEGADORES)
        ambiente.start()
        self.addCleanup(ambiente.stop)
        playwright = sync_playwright().start()
        self.addCleanup(playwright.stop)
        self.navegador = getattr(playwright, self.motor).launch()
        self.addCleanup(self.navegador.close)


class TeclasDuranteATroca(NavegadorCase):
    def setUp(self):
        super().setUp()
        self.primeira, self.segunda = self.perguntar("Primeira?"), self.perguntar("Segunda?")
        self.tela = self.navegador.new_page(viewport=dict(width=1280, height=800))
        self.tela.goto(self.casa)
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


class LinkCompridoNoMotivo(NavegadorCase):
    motor = "webkit"

    def conferir_botoes(self, medidas, largura, quantos):
        self.assertLessEqual(medidas["pagina"], largura)
        self.assertEqual(len(medidas["botoes"]), quantos)
        for botao in medidas["botoes"]:
            self.assertGreaterEqual(botao["esquerda"], 0)
            self.assertLessEqual(botao["direita"], largura)
            self.assertLessEqual(botao["largura_do_conteudo"], botao["largura_visivel"])

    def conferir_larguras(self, pergunta="Seguimos?"):
        for largura, altura, celular in ((320, 640, True), (390, 844, True), (1366, 768, False)):
            with self.subTest(largura=largura):
                tela = self.navegador.new_page(
                    viewport=dict(width=largura, height=altura), is_mobile=celular, has_touch=celular
                )
                tela.goto(self.casa)
                tela.get_by_role("heading", name=pergunta).wait_for(timeout=ESPERA_MS)
                tela.evaluate("document.fonts.ready")
                medidas = tela.evaluate(MEDIR_OPCOES)
                self.assertLessEqual(medidas["ferramentas"], medidas["topo"])
                self.conferir_botoes(medidas, largura, 2)
                tela.close()

    def test_a_pagina_cabe_na_tela_e_os_botoes_ficam_inteiros(self):
        self.perguntar(motivo=MOTIVO_COM_LINK)
        self.conferir_larguras()

    def test_comparando_textos_os_botoes_lado_a_lado_ficam_inteiros(self):
        opcoes = [dict(nome="Sim", texto="Segue agora."), dict(nome="Não", texto="Fica parada.")]
        cheia = dict(trava="a montagem do vídeo", se_errar="Dá para trocar a resposta depois, sem perder nada.")
        self.perguntar(PERGUNTA_LONGA, motivo=MOTIVO_COM_LINK, opcoes=opcoes, visual=None, **cheia)
        self.conferir_larguras(PERGUNTA_LONGA)

    def test_palavra_comum_do_motivo_fica_inteira(self):
        opcoes = [dict(nome=nome, texto="Segue agora.") for nome in ("Sim", "Não", "Talvez")]
        self.perguntar(motivo=MOTIVO_COMUM, opcoes=opcoes, recomendada="Sim", visual=None)
        for largura in (360, 390):
            with self.subTest(largura=largura):
                tela = self.navegador.new_page(viewport=dict(width=largura, height=844), is_mobile=True, has_touch=True)
                tela.goto(self.casa)
                tela.get_by_role("heading", name="Seguimos?").wait_for(timeout=ESPERA_MS)
                tela.evaluate("document.fonts.ready")
                self.assertEqual(tela.evaluate(PALAVRAS_PARTIDAS), [])
                self.assertLessEqual(tela.evaluate("document.documentElement.scrollWidth"), largura)
                tela.close()

    def test_palavra_larga_nao_empurra_botao_para_fora_da_tela(self):
        opcoes = [dict(nome=nome, texto="Segue agora.") for nome in ("Sim", "Não", "Talvez")]
        tela = self.navegador.new_page(viewport=dict(width=360, height=800), is_mobile=True, has_touch=True)
        for motivo in ("aproximadamente...", "RESPONSABILIDADE", "W" * 18, "W" * 19, MOTIVO_COM_LINK):
            pergunta = self.perguntar(motivo=motivo, opcoes=opcoes, recomendada="Sim", visual=None)
            tela.goto(self.casa)
            tela.locator(".motivo", has_text=motivo).wait_for(timeout=ESPERA_MS)
            tela.evaluate("document.fonts.ready")
            for largura in (320, 360, 800):
                with self.subTest(motivo=motivo, largura=largura):
                    tela.set_viewport_size(dict(width=largura, height=800))
                    self.conferir_botoes(tela.evaluate(MEDIR_OPCOES), largura, 3)
            self.mudar(pergunta, status="closed", reason="o agente fechou")

    def test_comparando_textos_longos_a_pagina_nao_rola_e_o_topo_nao_encolhe(self):
        opcoes = [dict(nome="Sim", texto="Segue agora. " * 60), dict(nome="Não", texto="Fica parada. " * 60)]
        self.perguntar(PERGUNTA_LONGA, opcoes=opcoes, visual=None)
        tela = self.navegador.new_page(viewport=dict(width=320, height=640), is_mobile=True, has_touch=True)
        tela.goto(self.casa)
        tela.get_by_role("heading", name=PERGUNTA_LONGA).wait_for(timeout=ESPERA_MS)
        tela.evaluate("document.fonts.ready")
        self.assertLessEqual(tela.evaluate("document.documentElement.scrollHeight"), 640)
        altura = tela.evaluate("""() => {
            document.querySelector('#anotar').style.height = '200px';
            return document.querySelector('header').getBoundingClientRect().height;
        }""")
        self.assertGreaterEqual(altura, 200)


if __name__ == "__main__":
    unittest.main()
