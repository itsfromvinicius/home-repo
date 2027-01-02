import base64
import os
import threading
import unittest
from unittest import mock

from scripts.test_crew_volta_respostas import RespostasCase

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:
    sync_playwright = None

NAVEGADORES = os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or os.path.expanduser("~/.cache/ms-playwright")
CASA_DAS_FOTOS = "https://github.com/user-attachments/assets/"
FOTOS = "## Evidence\n\n![antes](%santes) ![depois](%sdepois)\n" % (CASA_DAS_FOTOS, CASA_DAS_FOTOS)
PIXEL = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhWpPxQAAAABJRU5ErkJggg=="
)
RECUSADO = "O endereço de teste foi recusado"


class TresEntregas(RespostasCase):
    def setUp(self):
        super().setUp()
        self.gh.tarefa(13, 7, 3, "Só um ajuste por dentro")
        self.gh.fim(7, [11, 12, 13])
        self.gh.comentarios[7] = [self.gh.comentarios[7][0], self.gh.comentarios[7][-1]]
        self.gh.prs[1011]["body"] += "\n## Summary\n\nTestar: http://recusado.test\n\n" + FOTOS
        self.gh.entregar(12, muda="o botão fica maior")
        self.gh.entregar(13, muda="nada muda na tela", abre="")
        self.painel()

    def secao(self, ident):
        corpo = self.abrir()[2]
        inicio = corpo.index('id="%s"' % ident)
        fim = corpo.index("</section>" if ident != "respondidas" else '<p class="lido">', inicio)
        return corpo[inicio:fim]


class Lista(TresEntregas):
    def test_sem_nada_para_abrir_vai_para_o_fim_sem_botao_e_sem_contar(self):
        corpo = self.abrir()[2]
        self.assertIn("<b>2</b> entregas para testar", corpo)
        self.assertNotIn("nada muda na tela", self.secao("pronto"))
        informacao = self.secao("saber")
        self.assertIn("nada muda na tela", informacao)
        self.assertIn("Não há o que abrir.", informacao)
        self.assertNotIn("<button", informacao)
        self.assertLess(corpo.index('id="respondidas"'), corpo.index('id="saber"'))

    def test_endereco_recusado_mostra_o_depois_e_guarda_o_antes_ate_pedirem(self):
        corpo = self.abrir()[2]
        self.assertNotIn(RECUSADO, corpo)
        pronto = self.secao("pronto")
        antes = pronto.index('<details class="antes"><summary>Antes</summary>')
        self.assertLess(pronto.index('alt="depois"'), antes)
        self.assertGreater(pronto.index('alt="antes"'), antes)

    def test_o_cartao_informativo_e_a_foto_antes_saem_inteiros(self):
        informativo = '<div class="entrega"><b>nada muda na tela</b><p>Não há o que abrir.</p></div>'
        self.assertIn(informativo, self.secao("saber"))
        antes = '<img src="%santes" alt="antes" loading="lazy">' % CASA_DAS_FOTOS
        self.assertIn('<details class="antes"><summary>Antes</summary>%s</details>' % antes, self.secao("pronto"))

    def test_so_a_foto_que_se_chama_antes_fica_guardada(self):
        volta = self.crew.module("crew_volta")
        casos = {"Antes": True, "before_390": True, "tela": False, "depois, antes era outro": False, "gigantes": False}
        for nome, guardada in casos.items():
            with self.subTest(nome):
                self.assertEqual(volta.de_antes(dict(nome=nome)), guardada)

    def test_lista_vazia_so_diz_ainda_quando_nada_foi_entregue(self):
        self.assertIn('<p class="vazia">Nada para testar.</p>', self.secao("pronto"))
        for numero in (11, 12, 13):
            self.gh.issues[numero].update(state="open", state_reason=None)
        self.painel()
        self.assertIn('<p class="vazia">Nada para testar ainda.</p>', self.secao("pronto"))

    def test_respondida_sai_da_lista_e_do_numero(self):
        self.assertIn('<details id="respondidas" data-limpa="Não falta nada." hidden>', self.abrir()[2])
        self.enviar("bom")
        corpo = self.abrir()[2]
        self.assertIn("<b>1</b> entrega para testar", corpo)
        self.assertNotIn("a página se atualiza sozinha", self.secao("pronto"))
        self.assertIn('<details id="respondidas" data-limpa="Não falta nada.">\n', corpo)
        self.assertIn("<summary>Já respondidas (<span>1</span>)</summary>", corpo)
        self.assertIn("Avaliação guardada: Ficou bom.", self.secao("respondidas"))
        self.assertIn("<h1>Tudo ficou pronto.</h1>", corpo)

    def test_tudo_respondido_diz_que_nao_falta_nada(self):
        self.enviar("bom")
        self.enviar("ajuste", "maior", entrega=1012)
        corpo = self.abrir()[2]
        self.assertIn("<h1>Não falta nada.</h1>", corpo)
        self.assertIn("<b>0</b> entregas para testar", corpo)
        self.assertIn("Já respondidas (<span>2</span>)", corpo)
        self.assertNotIn("<li>", self.secao("pronto"))

    def test_titulo_numero_e_lista_saem_da_mesma_leitura_das_respostas(self):
        respostas = self.crew.module("crew_volta_respostas")
        with mock.patch.object(respostas, "ler", wraps=respostas.ler) as ler:
            self.abrir()
        self.assertEqual(ler.call_count, 1)

    def test_com_tarefa_sem_terminar_nao_diz_que_nao_falta_nada(self):
        self.gh.tarefa(14, 7, 4, "Ainda por fazer")
        self.painel()
        self.enviar("bom")
        self.enviar("bom", entrega=1012)
        self.assertNotIn("Não falta nada", self.abrir()[2])


@unittest.skipUnless(sync_playwright and os.path.isdir(NAVEGADORES), "playwright não está instalado")
class NoCelular(TresEntregas):
    def setUp(self):
        super().setUp()
        servidor = self.crew.module("crew_decisoes_servidor").montar(
            0, [self.casa], os.path.join(self.state, "conversa.py")
        )
        casa = "http://127.0.0.1:%d" % servidor.server_port
        servidor.origens = frozenset([casa])
        threading.Thread(target=servidor.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.shutdown)
        with mock.patch.dict(os.environ, PLAYWRIGHT_BROWSERS_PATH=NAVEGADORES):
            playwright = sync_playwright().start()
            self.addCleanup(playwright.stop)
            navegador = playwright.webkit.launch()
        self.addCleanup(navegador.close)
        celular = dict(viewport=dict(width=390, height=844), is_mobile=True, has_touch=True)
        self.tela = navegador.new_page(extra_http_headers=dict(Dono="sim"), **celular)
        self.tela.route(CASA_DAS_FOTOS + "*", lambda rota: rota.fulfill(body=PIXEL, content_type="image/png"))
        self.tela.goto(casa + "/volta")

    def foto(self, nome):
        if pasta := os.environ.get("FOTOS_DA_TELA"):
            self.tela.screenshot(path=os.path.join(pasta, f"{nome}.png"), full_page=True)

    def confere(self, faltam, respondidas, titulo):
        expect(self.tela.locator("#pronto li")).to_have_count(faltam)
        expect(self.tela.locator("#respondidas li")).to_have_count(respondidas)
        expect(self.tela.locator('.numero-pronto[href="#pronto"] b')).to_have_text(str(faltam))
        expect(self.tela.locator("h1")).to_have_text(titulo)

    def cartao(self, numero):
        return self.tela.locator('[data-entrega="%d"]' % numero)

    def test_responde_ate_esvaziar_troca_recarrega_e_falha(self):
        parte, fim = "Tudo ficou pronto.", "Não falta nada."
        self.confere(2, 0, parte)
        expect(self.tela.locator("#respondidas")).to_be_hidden()
        expect(self.tela.get_by_alt_text("antes")).to_be_hidden()
        self.foto("1-antes-de-responder")
        self.tela.route("**/api/volta", lambda rota: rota.abort())
        self.cartao(1011).get_by_role("button", name="Ficou bom").tap()
        expect(self.cartao(1011).get_by_role("status")).to_contain_text("Não confirmei.")
        self.confere(2, 0, parte)
        self.foto("2-envio-falhou")
        self.tela.unroute("**/api/volta")
        self.cartao(1011).get_by_text("Antes", exact=True).tap()
        expect(self.tela.get_by_alt_text("antes")).to_be_visible()
        self.cartao(1011).get_by_role("button", name="Ficou bom").tap()
        self.confere(1, 1, parte)
        expect(self.tela.locator('.numero-pronto[href="#pronto"]')).to_have_text("1 entrega para testar")
        expect(self.cartao(1011)).to_be_hidden()
        self.cartao(1012).get_by_role("button", name="Pedir ajuste").tap()
        self.cartao(1012).get_by_role("textbox").fill("maior ainda")
        self.cartao(1012).get_by_role("button", name="Enviar ajuste").tap()
        self.confere(0, 2, fim)
        expect(self.tela.locator("#pronto .vazia")).to_be_visible()
        self.foto("3-tudo-respondido")
        self.assertLess(self.tela.locator("#respondidas > summary").bounding_box()["height"], 60, "título partido")
        self.tela.get_by_text("Já respondidas (2)").tap()
        self.cartao(1012).get_by_role("button", name="Ficou bom").tap()
        expect(self.cartao(1012).get_by_role("status")).to_have_text("Avaliação guardada: Ficou bom.")
        self.confere(0, 2, fim)
        self.foto("4-trocada")
        self.cartao(1011).get_by_role("button", name="Pedir ajuste").tap()
        self.cartao(1011).get_by_role("textbox").fill("outra cor")
        self.cartao(1011).get_by_role("button", name="Enviar ajuste").tap()
        expect(self.cartao(1011).get_by_role("status")).to_contain_text("outra cor")
        expect(self.cartao(1011).get_by_role("textbox")).to_be_hidden()
        expect(self.tela.locator("#respondidas li").first.locator('[data-entrega="1011"]')).to_have_count(1)
        self.confere(0, 2, fim)
        self.tela.reload()
        self.confere(0, 2, fim)
        expect(self.cartao(1012)).to_be_hidden()
        self.tela.get_by_text("Já respondidas (2)").tap()
        expect(self.cartao(1012).get_by_role("status")).to_have_text("Avaliação guardada: Ficou bom.")

    def test_troca_que_falha_continua_mostrando_a_ultima_resposta_confirmada(self):
        self.enviar("ajuste", "maior", entrega=1012)
        self.tela.reload()
        self.tela.get_by_text("Já respondidas (1)").tap()
        situacao = self.cartao(1012).get_by_role("status")
        confirmada = situacao.text_content()
        self.assertIn("maior", confirmada)
        self.tela.route("**/api/volta", lambda rota: rota.abort())
        for _ in range(2):
            self.cartao(1012).get_by_role("button", name="Ficou bom").tap()
            expect(situacao).to_contain_text("Não confirmei.")
        lida = situacao.text_content()
        self.assertTrue(lida.endswith("toque de novo. Última resposta confirmada: " + confirmada), lida)
        self.assertEqual(lida.count("Última resposta confirmada"), 1, lida)
        self.foto("5-troca-falhou")
        self.tela.unroute("**/api/volta")
        self.cartao(1012).get_by_role("button", name="Ficou bom").tap()
        expect(situacao).to_have_text("Avaliação guardada: Ficou bom.")
        self.tela.route("**/api/volta", lambda rota: rota.abort())
        self.cartao(1012).get_by_role("button", name="Ficou bom").tap()
        expect(situacao).to_contain_text("Última resposta confirmada: Avaliação guardada: Ficou bom.")


if __name__ == "__main__":
    unittest.main()
