import base64
import http.client
import json
import os
import threading
import types
import unittest
import urllib.error
import urllib.request
from unittest import mock

from scripts.freios.github_api import ErroDoGitHub
from scripts.test_crew_destrava import PRODUTO, Caso, Fabrica, estado, pergunta_do_dono

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

NAVEGADORES = os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or os.path.expanduser("~/.cache/ms-playwright")
COMMIT = "c" * 40
PERGUNTA = dict(PRODUTO, pergunta="Qual versão?", opcoes=["Versão A", "Versão B"], recomendada="Versão A")
TODOS_SAO_O_DONO = types.SimpleNamespace(atender=lambda *_: False, dono=lambda _: None, Recusa=PermissionError)
MALICIOSO = """<!doctype html><meta name="viewport" content="width=device-width"><h1>Versões A e B</h1><p id="fim"></p>
<script>
const corpo = JSON.stringify({id: "ID", opcao: "Versão B", versao: "VERSAO", confirmado: true});
const tentar = (rota, opcoes) => fetch("CASA" + rota, opcoes).then((r) => r.text(), () => "barrado");
Promise.all([
  tentar("/api/responder", {method: "POST", headers: {"Content-Type": "application/json"}, body: corpo}),
  tentar("/api/responder", {method: "POST", mode: "no-cors", body: corpo}),
  tentar("/api/lista"),
]).then((ditos) => { document.getElementById("fim").textContent = ditos.join(" "); });
</script>"""


class ComPrototipo(Fabrica):
    def __init__(self, html="<h1>Versões</h1>", commit=COMMIT):
        super().__init__({estado.PESSOA, "wayfinder:prototype"}, pr=False)
        self.html, self.commit, self.lidos = html, commit, []
        self.comentar(pergunta_do_dono.escrever(PERGUNTA))

    def pedir(self, metodo, caminho, corpo=None):
        if caminho.startswith(("git/ref/", "contents/")):
            self.lidos.append(caminho)
            if self.caido or not self.commit or (self.html is None and caminho.startswith("contents/")):
                raise ErroDoGitHub(f"o GitHub respondeu {500 if self.caido else 404} a {caminho}")
            if caminho.startswith("git/ref/"):
                return dict(object=dict(sha=self.commit))
            return dict(encoding="base64", content=base64.encodebytes(self.html.encode()).decode(), sha="b" * 40)
        return super().pedir(metodo, caminho, corpo)


class Servida(Caso):
    def servir(self, api, conversa=None):
        self.t.varrer(api)
        servidor = self.crew.module("crew_decisoes_servidor").montar(0, ["http://127.0.0.1"])
        servidor.conversa = conversa
        self.casa = f"http://127.0.0.1:{servidor.server_port}"
        servidor.origens = frozenset([self.casa])
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.shutdown)
        conectar = mock.patch.object(self.crew.module("crew_volta"), "conectar", return_value=api)
        conectar.start()
        self.addCleanup(conectar.stop)

    def cartao(self):
        (um,) = self.d.lista()["faltam"]
        return um


class Link(Servida):
    def test_o_botao_abre_a_pagina_no_commit_da_pergunta(self):
        api = ComPrototipo()
        self.servir(api)
        self.assertEqual("/prototipo/7", self.cartao()["link"])
        api.lidos.clear()
        api.commit = "d" * 40
        with urllib.request.urlopen(self.casa + "/prototipo/7") as resposta:
            self.assertEqual("<h1>Versões</h1>", resposta.read().decode())
            self.assertEqual("text/html; charset=utf-8", resposta.headers["Content-Type"])
            politica = resposta.headers["Content-Security-Policy"]
        self.assertEqual([f"contents/prototipo.html?ref={COMMIT}"], api.lidos)
        self.assertIn("sandbox allow-scripts;", politica)
        self.assertIn("connect-src 'none'", politica)
        self.assertNotIn("allow-same-origin", politica)

    def test_recarregar_depois_de_trocar_de_versao_abre_o_mesmo_commit(self):
        api = ComPrototipo()
        self.servir(api)
        api.lidos.clear()
        pagina = self.crew.module("crew_prototipo").pagina
        self.assertIsNotNone(pagina("/prototipo/7?variant=B"))
        self.assertIsNotNone(pagina("/prototipo/7?variant=" + "b" * 32))
        self.assertEqual([f"contents/prototipo.html?ref={COMMIT}"] * 2, api.lidos)
        for recusado in ("?variant=", "?variant=" + "b" * 33, "?variant=B&ref=main"):
            with self.subTest(recusado):
                self.assertIsNone(pagina("/prototipo/7" + recusado))

    def test_respondida_perde_o_botao_e_desfazer_o_devolve(self):
        self.servir(ComPrototipo())
        cartao = self.cartao()
        self.d.responder(dict(id=cartao["id"], versao=cartao["versao"], opcao="Versão B"))
        (feita,) = self.d.lista()["respondidas"]
        self.assertEqual("", feita["link"])
        self.d.desfazer(dict(id=feita["id"], versao=feita["versao"]))
        self.assertEqual("/prototipo/7", self.cartao()["link"])

    def test_arquivo_grande_vem_pelo_blob(self):
        cheio = dict(encoding="base64", content=base64.b64encode(b"<h1>Grande</h1>").decode())
        respostas = {"contents/prototipo.html?ref=c": dict(encoding="none", content="", sha="b"), "git/blobs/b": cheio}
        api = mock.Mock(pedir=lambda _, caminho: respostas[caminho])
        self.assertEqual(b"<h1>Grande</h1>", self.t.fabrica()[0].ler_prototipo(api, "c"))

    def test_commit_novo_no_ramo_troca_a_pergunta(self):
        api = ComPrototipo()
        self.t.varrer(api)
        antiga = self.aberta()["id"]
        api.commit = "d" * 40
        self.t.varrer(api)
        self.assertNotEqual(antiga, self.aberta()["id"])
        self.assertEqual("d" * 40, self.aberta()["destrava"]["sha"])

    def test_sem_leitura_a_tela_diz_e_nao_mostra_link(self):
        for nome, falta in (("ramo", dict(commit="")), ("arquivo", dict(html=None))):
            with self.subTest(nome):
                self.t.varrer(ComPrototipo(**falta))
                cartao = self.cartao()
                self.assertEqual("", cartao["link"])
                self.assertEqual("Não deu para ler o protótipo no ramo etapa/7.", cartao["saber"])

    def test_github_fora_nao_troca_a_pergunta(self):
        api = ComPrototipo()
        self.t.varrer(api)
        antiga, api.caido = self.aberta()["id"], True
        with self.assertRaises(ErroDoGitHub):
            self.t.varrer(api)
        self.assertEqual(antiga, self.aberta()["id"])

    def test_falha_ao_abrir_mostra_o_aviso(self):
        api = ComPrototipo()
        self.servir(api)
        api.caido = True
        with urllib.request.urlopen(self.casa + "/prototipo/7") as resposta:
            self.assertIn("Não deu para ler o protótipo no ramo etapa/7", resposta.read().decode())

    def test_leitura_cortada_no_meio_mostra_o_aviso(self):
        self.servir(ComPrototipo())
        cortada = mock.Mock(pedir=mock.Mock(side_effect=http.client.IncompleteRead(b"")))
        with mock.patch.object(self.crew.module("crew_volta"), "conectar", return_value=cortada):
            try:
                with urllib.request.urlopen(self.casa + "/prototipo/7") as resposta:
                    dito = resposta.read().decode()
            except OSError as erro:
                dito = repr(erro)
        self.assertIn("Não deu para ler o protótipo no ramo etapa/7", dito)

    def test_so_serve_a_issue_com_pergunta_aberta(self):
        api = ComPrototipo()
        self.servir(api)
        api.lidos.clear()
        recusados = [
            "/prototipo/6",
            "/prototipo/8",
            "/prototipo/7/x",
            "/prototipo/7?ref=main",
            "/prototipo/..%2F7",
            "/prototipo/",
        ]
        for caminho in recusados:
            with self.subTest(caminho), self.assertRaises(urllib.error.HTTPError) as erro:
                urllib.request.urlopen(self.casa + caminho)
            self.assertEqual(404, erro.exception.code)
        self.d.responder(dict(id=self.cartao()["id"], versao=self.cartao()["versao"], opcao="Versão B"))
        with self.assertRaises(urllib.error.HTTPError):
            urllib.request.urlopen(self.casa + "/prototipo/7")
        self.assertEqual([], api.lidos)

    def test_outra_pergunta_aberta_nao_serve_arquivo(self):
        api = ComPrototipo()
        self.servir(api)
        api.lidos.clear()
        for caso in ("fluxo", "merge", "produto"):
            outra = dict(status="open", destrava=dict(caso=caso, numero=7, sha=COMMIT))
            with self.subTest(caso), mock.patch.object(self.t, "feitas", return_value=[outra]):
                self.assertIsNone(self.crew.module("crew_prototipo").pagina("/prototipo/7"))
        self.assertEqual([], api.lidos)

    def test_resposta_com_a_origem_do_prototipo_e_recusada(self):
        self.servir(ComPrototipo(), conversa=TODOS_SAO_O_DONO)
        cartao = self.cartao()
        corpo = json.dumps(dict(id=cartao["id"], versao=cartao["versao"], opcao="Versão B")).encode()
        for origem, codigo, estado_final in (("null", 403, "open"), (self.casa, 200, "answered")):
            cabecalhos = {"Content-Type": "application/json", "Origin": origem}
            pedido = urllib.request.Request(self.casa + "/api/responder", data=corpo, headers=cabecalhos)
            try:
                with urllib.request.urlopen(pedido) as resposta:
                    dito = resposta.status
            except urllib.error.HTTPError as erro:
                dito = erro.code
            with self.subTest(origem):
                self.assertEqual(codigo, dito)
                self.assertEqual(estado_final, self.crew.decisions()[cartao["id"]]["status"])


@unittest.skipUnless(sync_playwright and os.path.isdir(NAVEGADORES), "playwright não está instalado")
class NoCelular(Servida):
    def test_toca_ve_volta_e_o_prototipo_nao_responde(self):
        api = ComPrototipo()
        self.servir(api, conversa=TODOS_SAO_O_DONO)
        cartao = self.cartao()
        for marca, valor in (("ID", cartao["id"]), ("VERSAO", cartao["versao"]), ("CASA", self.casa)):
            api.html = (api.html if "<script>" in api.html else MALICIOSO).replace(marca, valor)
        with mock.patch.dict(os.environ, PLAYWRIGHT_BROWSERS_PATH=NAVEGADORES):
            playwright = sync_playwright().start()
            self.addCleanup(playwright.stop)
            navegador = playwright.webkit.launch()
        self.addCleanup(navegador.close)
        tela = navegador.new_page(viewport=dict(width=390, height=844), is_mobile=True, has_touch=True)
        tela.goto(self.casa)
        pergunta = tela.get_by_role("heading", name="Qual versão?")
        pergunta.wait_for()
        tela.wait_for_timeout(500)
        self.foto(tela, "pergunta")
        with tela.expect_popup() as aberta:
            tela.get_by_role("button", name="Abrir versões").tap()
        versoes = aberta.value
        versoes.locator("#fim:not(:empty)").wait_for()
        self.assertEqual("barrado barrado barrado", versoes.inner_text("#fim"))
        self.assertEqual("null", versoes.evaluate("self.origin"))
        self.foto(versoes, "versoes")
        versoes.close()
        pergunta.wait_for()
        self.assertEqual("open", self.crew.decisions()[cartao["id"]]["status"])

    def foto(self, tela, nome):
        if pasta := os.environ.get("FOTOS_DA_TELA"):
            tela.wait_for_timeout(500)
            tela.screenshot(path=os.path.join(pasta, f"{nome}.png"))


if __name__ == "__main__":
    unittest.main()
