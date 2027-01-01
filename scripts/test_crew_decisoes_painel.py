import json
import os
import unittest
from unittest import mock

from scripts.test_crew_decisoes_navegador import ESPERA_MS, NavegadorCase

CONVERSA = """
import json

JS = b'''
const botao = () => {
  if (document.querySelector(".cv-casa")) return;
  const feito = document.createElement("button");
  feito.className = "cv-casa";
  feito.textContent = "Falar com o chief";
  document.body.append(feito);
};
botao();
globalThis.Conversa = { montar: botao };
'''
recebidos = []

class Recusa(Exception):
    codigo = 403

def dono(h):
    pass

def mandar(h, tipo, dados):
    h.send_response(200)
    h.send_header("Content-Type", tipo)
    h.send_header("Content-Length", str(len(dados)))
    h.end_headers()
    h.wfile.write(dados)
    return True

def atender(h, origens):
    if h.path == "/conversa.js":
        return mandar(h, "text/javascript", JS)
    if h.path != "/api/conversa":
        return False
    recebidos.append(json.loads(h.rfile.read(int(h.headers["Content-Length"]))))
    return mandar(h, "application/json", b'{"ok": true}')
"""


class DecisoesEPainel(NavegadorCase):
    def setUp(self):
        super().setUp()
        caminho = os.path.join(self.state, "conversa.py")
        with open(caminho, "w", encoding="utf-8") as f:
            f.write(CONVERSA)
        self.conversa = self.crew.module("crew_decisoes_servidor").carregar_conversa(caminho)
        self.servidor.conversa = self.conversa

    def abrir(self, titulo, esquema="light"):
        tela = self.navegador.new_page(viewport=dict(width=390, height=844), color_scheme=esquema)
        tela.goto(self.casa)
        tela.get_by_role("heading", name=titulo).wait_for(timeout=ESPERA_MS)
        tela.wait_for_timeout(500)
        return tela

    def conferir(self, tela, nada_depende):
        self.assertEqual(tela.get_by_text("Falar com o chief").count(), 0)
        link = tela.get_by_role("link", name="Painel da volta")
        self.assertTrue(link.is_visible())
        self.assertEqual(link.get_attribute("href"), "/volta")
        self.assertEqual(tela.get_by_text("Nada depende de você agora.").is_visible(), nada_depende)
        self.assertLessEqual(tela.evaluate("document.documentElement.scrollWidth"), 390)

    def ir_ao_painel_pelo_teclado(self, tela):
        tela.get_by_role("link", name="Painel da volta").focus()
        tela.keyboard.press("Enter")
        tela.wait_for_url(self.casa + "/volta", timeout=ESPERA_MS)

    def test_com_pergunta_e_no_fim_sem_o_botao_e_com_o_painel(self):
        self.perguntar("Seguimos?")
        for esquema in ("light", "dark"):
            with self.subTest(esquema):
                self.conferir(self.abrir("Seguimos?", esquema), False)
        tela = self.abrir("Seguimos?")
        tela.locator('[data-opcao="Sim"]').click()
        tela.get_by_role("heading", name="Recebido: Sim").wait_for(timeout=ESPERA_MS)
        self.conferir(tela, True)
        self.ir_ao_painel_pelo_teclado(tela)

    def test_sem_pergunta_diz_que_nada_depende_dele(self):
        tela = self.abrir("Nada para decidir agora")
        self.conferir(tela, True)
        self.ir_ao_painel_pelo_teclado(tela)

    def test_pergunta_deixada_para_depois_ainda_depende_dele(self):
        self.perguntar("Seguimos?")
        tela = self.abrir("Seguimos?")
        tela.get_by_role("button", name="Depois").click()
        tela.get_by_role("button", name="Ver as que deixei para depois (1)").wait_for(timeout=ESPERA_MS)
        self.conferir(tela, False)

    def test_pergunta_que_ficou_para_amanha_ainda_depende_dele(self):
        with mock.patch.dict(os.environ, CREW_DECISOES_TETO="1"):
            self.perguntar("Seguimos?")
            self.perguntar("E depois?")
            tela = self.abrir("Seguimos?")
            tela.locator('[data-opcao="Sim"]').click()
            tela.get_by_text("Mais 1 fica para amanhã.").wait_for(timeout=ESPERA_MS)
            self.conferir(tela, False)

    def test_resposta_que_nao_saiu_ainda_depende_dele(self):
        self.perguntar("Seguimos?")
        tela = self.abrir("Seguimos?")
        tela.route("**/api/responder", lambda rota: rota.abort())
        tela.locator('[data-opcao="Sim"]').click()
        tela.get_by_role("heading", name="1 NÃO enviada").wait_for(timeout=ESPERA_MS)
        self.conferir(tela, False)

    def test_ir_ao_painel_anotando_guarda_a_nota_aberta(self):
        self.perguntar("Seguimos?")
        tela = self.abrir("Seguimos?")
        tela.keyboard.press("a")
        tela.locator("#slide h1").click()
        tela.keyboard.type("trocar a capa")
        tela.get_by_role("link", name="Painel da volta").click()
        tela.wait_for_url(self.casa + "/volta", timeout=ESPERA_MS)
        with tela.expect_response("**/api/anotar", timeout=ESPERA_MS):
            tela.locator('.numero-pronto[href="/"]').click()
        [nota] = self.crew.module("crew_notas").ler().values()
        self.assertEqual(nota["texto"], "trocar a capa")

    def test_encerrar_continua_avisando_o_chief(self):
        tela = self.abrir("Nada para decidir agora")
        tela.get_by_role("button", name="Encerrar").click()
        tela.get_by_text("Encerrada ✓").wait_for(timeout=ESPERA_MS)
        [aviso] = self.conversa.recebidos
        self.assertEqual((aviso["encerra"], aviso["assunto"]), (True, "Fim das decisões"))

    def test_sem_conversa_encerra_sem_avisar(self):
        self.servidor.conversa = None
        tela = self.abrir("Nada para decidir agora")
        pedidos = []
        tela.on("request", lambda p: pedidos.append(json.dumps(p.url)))
        tela.get_by_role("button", name="Encerrar").click()
        tela.get_by_text("Encerrada ✓").wait_for(timeout=ESPERA_MS)
        self.assertFalse([u for u in pedidos if "/api/conversa" in u])


if __name__ == "__main__":
    unittest.main()
