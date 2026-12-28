import json
import os
import subprocess
import sys
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

from . import (
    app,
    conectar,
    dono,
    fila,
    ideias,
    toque,
)

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:
    sync_playwright = None

TELAS = Path(app.__file__).with_name("telas")
TEXTO = "Ideia de teste: <b>fica literal</b>\n e guarda a segunda linha."


def comando(pasta, *args, entrada=None):
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "scripts.posts_x",
            args[0],
            "--pasta",
            str(pasta),
            *args[1:],
        ],
        input=entrada,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


class Caixa(unittest.TestCase):
    def setUp(self):
        temporaria = TemporaryDirectory()
        self.addCleanup(temporaria.cleanup)
        self.pasta = Path(temporaria.name) / "posts"

    def ligar(self):
        ajuste = patch.object(fila, "PASTA", self.pasta)
        ajuste.start()
        self.addCleanup(ajuste.stop)
        servidor = app.servidor(self.pasta, 0, TELAS, None)
        self.addCleanup(servidor.server_close)
        threading.Thread(target=servidor.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.addCleanup(servidor.shutdown)
        return f"http://127.0.0.1:{servidor.server_port}/app/"

    def test_comando_anexa_na_mesma_ideia_e_recusa_nao_volta(self):
        ident, resposta = comando(self.pasta, "ideia", entrada=TEXTO).split(": ")
        self.assertEqual(resposta, "anotada em Meus posts → Outras ideias\n")
        pedido = {"acao": "abrir", "id": ident}
        self.assertEqual(ideias.consultar(self.pasta, pedido), {"texto": TEXTO, "rascunho": []})
        partes = ["Primeira", "Segunda", "Terceira\ninteira"]
        comando(self.pasta, "ideia-rascunho", ident, entrada=json.dumps(partes))
        self.assertEqual(ideias.consultar(self.pasta, pedido)["rascunho"], partes)
        self.assertEqual(
            ideias.decidir(self.pasta, pedido | {"acao": "aprovar"}),
            {"estado": "aprovada"},
        )
        self.assertEqual(ideias.consultar(self.pasta, {})["ideias"][0]["estado"], "aprovada")
        ideias.decidir(self.pasta, pedido | {"acao": "recusar"})
        repetida = comando(self.pasta, "ideia", entrada=TEXTO.upper())
        self.assertEqual(repetida, f"{ident}: já decidida antes; continua fora de Outras ideias\n")
        self.assertEqual(ideias.consultar(self.pasta, {})["ideias"], [])
        with self.assertRaises(ValueError):
            ideias.consultar(self.pasta, pedido)
        with self.assertRaises(ValueError):
            ideias.anexar(self.pasta, ident, partes)
        self.assertFalse((self.pasta / "fila.json").exists())
        self.assertFalse((self.pasta / "revisar").exists())

    def test_fila_separa_e_desfaz_apenas_a_mesma_decisao(self):
        primeira = ideias.anotar(self.pasta, TEXTO)
        aprovada = ideias.anotar(self.pasta, "Aprovada antes")
        recusada = ideias.anotar(self.pasta, "Recusada antes")
        ideias.decidir(self.pasta, {"id": aprovada, "acao": "aprovar"})
        ideias.decidir(self.pasta, {"id": recusada, "acao": "recusar"})
        antes = ideias._ler(self.pasta)
        lista = {"acao": "listar", "fila": True}
        for acao in ("aprovar", "recusar"):
            with self.subTest(acao=acao):
                pedido = {"id": primeira, "tentativa": str(uuid4())}
                ideias.decidir(self.pasta, pedido | {"acao": acao})
                grupos = ideias.consultar(self.pasta, lista)
                self.assertEqual(grupos["pendente"], [])
                self.assertEqual(
                    [i["id"] for i in grupos["aprovada"]], [aprovada, primeira] if acao == "aprovar" else [aprovada]
                )
                with self.assertRaises(ValueError):
                    ideias.decidir(self.pasta, pedido | {"acao": "recusar"})
                with self.assertRaises(ValueError):
                    ideias.decidir(self.pasta, pedido | {"acao": "desfazer", "tentativa": str(uuid4())})
                ideias.decidir(self.pasta, pedido | {"acao": "desfazer"})
                [vista] = ideias.consultar(self.pasta, lista)["pendente"]
                self.assertEqual(vista["texto"], TEXTO)
                with self.assertRaises(ValueError):
                    ideias.decidir(self.pasta, pedido | {"acao": "desfazer"})
        depois = ideias._ler(self.pasta)
        self.assertEqual((depois[aprovada], depois[recusada]), (antes[aprovada], antes[recusada]))

    def test_recusa_em_grupo_e_atomica_e_desfaz_os_mesmos_ids(self):
        ids = [ideias.anotar(self.pasta, f"Ficha inventada {n:02}") for n in range(3)]
        pedido = {"ids": ids[:2], "tentativa": str(uuid4())}
        arquivo = self.pasta / ideias.ARQUIVO
        antes = arquivo.read_bytes()
        for grupo in ([ids[0], "ausente"], [ids[0], ids[0]], ids * 4):
            with self.subTest(grupo=grupo), self.assertRaises(ValueError):
                ideias.decidir(self.pasta, pedido | {"acao": "recusar", "ids": grupo})
            self.assertEqual(arquivo.read_bytes(), antes)
        ideias.decidir(self.pasta, pedido | {"acao": "recusar"})
        lista = {"acao": "listar", "fila": True}
        self.assertEqual([x["id"] for x in ideias.consultar(self.pasta, lista)["pendente"]], ids[2:])
        ideias.decidir(self.pasta, pedido | {"acao": "desfazer"})
        self.assertEqual({x["id"] for x in ideias.consultar(self.pasta, lista)["pendente"]}, set(ids))

    def guardar(self, caixa):
        ideias._gravar(self.pasta, caixa)

    def test_ideia_do_dono_fica_no_topo_e_a_lista_vem_em_paginas(self):
        for n in range(21):
            ideias.anotar(self.pasta, f"Ideia {n}")
        caixa = ideias._ler(self.pasta)
        alheia = ideias.identidade("de fora")
        self.guardar(caixa | {alheia: {"texto": "de fora", "dono": False, "data": "9999", "pontos": 9}})
        primeira = ideias.consultar(self.pasta, {})
        self.assertEqual([i["titulo"] for i in primeira["ideias"]], [f"Ideia {n}" for n in range(20, 0, -1)])
        self.assertEqual((primeira["total"], primeira["anterior"]), (22, None))
        segunda = ideias.consultar(self.pasta, {"inicio": 20})
        self.assertEqual([i["titulo"] for i in segunda["ideias"]], ["Ideia 0", "de fora"])
        self.assertEqual(segunda["anterior"], 0)
        for inicio in (-1, "0", True):
            with self.assertRaises(ValueError):
                ideias.consultar(self.pasta, {"inicio": inicio})

    def test_repetir_guarda_a_primeira_e_o_dono_assume_a_ideia_alheia(self):
        frase = "Xícara turquesa inventada"
        ident = ideias.anotar(self.pasta, frase)
        antes = ideias._ler(self.pasta)
        self.assertEqual(ideias.anotar(self.pasta, f" {'  '.join(frase.upper().split())}\n"), ident)
        self.assertEqual(ideias._ler(self.pasta), antes)
        self.guardar({ident: {"texto": frase.lower(), "dono": False, "data": "2026", "rascunho": ["Parte"]}})
        ideias.anotar(self.pasta, frase)
        self.assertEqual(
            ideias.consultar(self.pasta, {"acao": "abrir", "id": ident}),
            {"texto": frase, "rascunho": ["Parte"]},
        )
        self.assertTrue(ideias.consultar(self.pasta, {})["ideias"][0]["dono"])

    def test_vazio_rascunho_torto_e_acao_estranha_nao_gravam(self):
        with self.assertRaises(ValueError):
            ideias.anotar(self.pasta, " \n")
        ident = ideias.anotar(self.pasta, "x" * 136)
        self.assertEqual(ideias.consultar(self.pasta, {})["ideias"][0]["titulo"], "x" * 135 + "…")
        antes = ideias._ler(self.pasta)
        for partes in ("texto", [], ["boa", " "], [1]):
            with self.assertRaises(ValueError):
                ideias.anexar(self.pasta, ident, partes)
        with self.assertRaises(ValueError):
            ideias.decidir(self.pasta, {"acao": "apagar", "id": ident})
        self.assertEqual(ideias._ler(self.pasta), antes)

    def test_dono_le_e_decide_pelo_app_e_pedido_torto_e_recusado(self):
        url = self.ligar() + "ideias"
        ident = ideias.anotar(self.pasta, TEXTO)

        def pedir(corpo):
            with urlopen(Request(url, corpo, {"X-Na-Mao": "1"}), timeout=3) as resposta:
                return json.loads(resposta.read())

        with patch.object(dono, "e_o_dono", return_value=True):
            self.assertEqual(pedir(json.dumps({"acao": "abrir", "id": ident}).encode())["texto"], TEXTO)
            for corpo in (b"[]", b"{", b'{"acao": "apagar"}', b'{"acao": "listar"}' + b" " * 1024):
                with self.subTest(corpo=corpo[:20]), self.assertRaises(HTTPError) as erro:
                    pedir(corpo)
                self.assertEqual(erro.exception.code, 409)
            aprovar = json.dumps({"acao": "aprovar", "id": ident}).encode()
            self.assertEqual(pedir(aprovar), {"estado": "aprovada"})
            self.assertEqual(pedir(b'{"acao": "listar"}')["ideias"][0]["estado"], "aprovada")

    def test_lista_no_dom_sem_navegador(self):
        subprocess.run(["node", "--test", TELAS / "outras.test.cjs"], check=True)

    def test_sem_dono_nao_le_nem_decide(self):
        url = self.ligar() + "ideias"
        for acao in ("listar", "abrir", "recusar", "desfazer"):
            with (
                patch.object(dono, "e_o_dono", return_value=False),
                patch.object(ideias, "_ler") as ler,
            ):
                pedido = Request(url, json.dumps({"acao": acao}).encode(), {"X-Na-Mao": "1"})
                with self.assertRaises(HTTPError) as erro:
                    urlopen(pedido, timeout=3)
                self.assertEqual(erro.exception.code, 403)
                self.assertEqual(erro.exception.headers["Cache-Control"], "no-store")
                ler.assert_not_called()


@unittest.skipUnless(sync_playwright, "Playwright é instalado no CI")
class Navegador(unittest.TestCase):
    def _abrir(self, browser, url):
        pagina = browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True, service_workers="block")
        pagina.goto(url)
        pagina.locator("#outras").tap()
        expect(pagina.get_by_text("200 sem decisão")).to_be_visible()
        expect(pagina.locator("#ideias li")).to_have_count(10)
        self._layout_lote(pagina, 10)
        expect(pagina.get_by_role("button", name="Desfazer")).to_be_hidden()
        if pasta := os.environ.get("FOTOS_IDEIAS"):
            pagina.screenshot(path=Path(pasta) / "ideias-rodada-390.png")
        return pagina

    def _layout_lote(self, pagina, quantidade):
        texto = "Recusar 1 restante" if quantidade == 1 else f"Recusar {quantidade} restantes"
        lote = pagina.get_by_role("button", name=texto, exact=True)
        aba = pagina.get_by_role("button", name="Rodada", exact=True)
        aprovadas = pagina.get_by_role("button", name="Aprovadas", exact=False)
        caixa, esquerda, direita = lote.bounding_box(), aba.bounding_box(), aprovadas.bounding_box()
        self.assertAlmostEqual(caixa["x"], esquerda["x"], delta=1)
        self.assertAlmostEqual(caixa["x"] + caixa["width"], direita["x"] + direita["width"], delta=1)
        self.assertEqual(
            lote.evaluate(
                "no => { const r = document.createRange(); r.selectNodeContents(no); return r.getClientRects().length; }"
            ),
            1,
        )
        expect(pagina.get_by_role("button", name="Mais 10")).to_be_hidden()
        expect(pagina.locator("#ideias").get_by_role("button", name="Parar", exact=True)).to_be_hidden()

    def _sequencia(self, pagina):
        linhas = pagina.locator("#ideias li")
        pedidos = []
        pagina.on("request", lambda req: pedidos.append(req.post_data_json) if req.url.endswith("/ideias") else None)
        botao = linhas.first.get_by_role("button", name="Aprovar")
        caixa_botao = botao.bounding_box()
        x = caixa_botao["x"] + caixa_botao["width"] / 2
        y = caixa_botao["y"] + caixa_botao["height"] / 2
        with pagina.expect_response(lambda r: r.url.endswith("/ideias")):
            pagina.touchscreen.tap(x, y)
            pagina.touchscreen.tap(x, y)
        expect(linhas).to_have_count(9)
        self.assertEqual([p["acao"] for p in pedidos], ["aprovar"])
        self._layout_lote(pagina, 9)
        voltar = pagina.get_by_role("button", name="Desfazer").bounding_box()
        rodada = pagina.get_by_role("button", name="Rodada", exact=True).bounding_box()
        self.assertAlmostEqual(voltar["x"], rodada["x"], delta=1)
        for n in range(198, 189, -1):
            pagina.wait_for_timeout(355)
            linhas.first.get_by_role("button", name="Recusar").tap()
            expect(pagina.get_by_text(f"{n} sem decisão")).to_be_visible()
        expect(linhas).to_have_count(0)
        expect(pagina.get_by_role("button", name="Mais 10")).to_be_visible()
        expect(pagina.locator("#ideias").get_by_role("button", name="Parar", exact=True)).to_be_visible()
        expect(pagina.locator(".lote-ideias")).to_be_hidden()
        pagina.get_by_role("button", name="Desfazer").tap()
        expect(linhas).to_have_count(1)
        self._layout_lote(pagina, 1)
        pagina.get_by_role("button", name="Aprovadas (1)").tap()
        expect(linhas).to_have_count(1)
        expect(linhas.first).to_contain_text("Ideia inventada 199")
        pagina.get_by_role("button", name="Rodada", exact=True).tap()
        self.assertEqual(sum(p["acao"] == "recusar" for p in pedidos), 9)
        pasta = os.environ.get("FOTOS_IDEIAS")
        if pasta:
            pagina.screenshot(path=Path(pasta) / "ideias-390.png")

    def _falha_e_consulta(self, pagina, caixa):
        linhas = pagina.locator("#ideias li")
        pagina.get_by_role("button", name="Desfazer").tap()
        expect(linhas).to_have_count(2)

        def falhar(rota):
            if rota.request.post_data_json["acao"] == "aprovar":
                rota.fulfill(status=503)
            else:
                rota.continue_()

        pagina.route("**/ideias", falhar)
        anterior = linhas.first.inner_text()
        linhas.first.get_by_role("button", name="Aprovar").tap()
        expect(pagina.get_by_text("Não deu para salvar. A ideia voltou.")).to_be_visible()
        self.assertEqual(linhas.first.inner_text(), anterior)
        pagina.unroute("**/ideias", falhar)
        resto = pagina.get_by_role("button", name="Recusar 2 restantes", exact=True)
        pagina.wait_for_timeout(355)
        with pagina.expect_response(
            lambda r: r.url.endswith("/ideias") and r.request.post_data_json.get("acao") == "recusar"
        ) as grupo:
            resto.tap()
        self.assertTrue(grupo.value.ok)
        self.assertEqual(len(grupo.value.request.post_data_json["ids"]), 2)
        expect(linhas).to_have_count(0)
        pagina.get_by_role("button", name="Desfazer").tap()
        expect(linhas).to_have_count(2)
        self.assertEqual(linhas.first.inner_text(), anterior)
        pagina.wait_for_timeout(355)
        resto.tap()
        pagina.get_by_role("button", name="Mais 10").tap()
        expect(linhas).to_have_count(10)
        fresquinha = "Ideia que acabou de chegar"
        ideias.anotar(caixa.pasta, fresquinha)
        pagina.locator("#ideias section").evaluate("no => no.scrollTop = 300")
        pagina.wait_for_timeout(4200)
        self.assertEqual(pagina.locator("#ideias section").evaluate("no => no.scrollTop"), 300)
        expect(pagina.get_by_text("190 sem decisão")).to_be_visible()
        pagina.locator("#ideias section").evaluate("no => no.scrollTop = 0")
        pagina.get_by_role("button", name="Rodada", exact=True).tap()
        expect(pagina.get_by_text("191 sem decisão")).to_be_visible(timeout=10000)
        expect(linhas).to_have_count(10)
        expect(linhas.first).not_to_contain_text(fresquinha)

    def _consulta_atrasada_e_volta_da_aprovacao(self, pagina, caixa):
        atrasada = []

        def segurar(rota):
            if rota.request.post_data_json["acao"] == "listar" and not atrasada:
                atrasada.append((rota, rota.fetch()))
            else:
                rota.continue_()

        pagina.route("**/ideias", segurar)
        with pagina.expect_request(
            lambda r: r.url.endswith("/ideias") and r.post_data_json["acao"] == "listar", timeout=9000
        ):
            pass
        linhas = pagina.locator("#ideias li")
        corpo = pagina.locator("#ideias section")
        corpo.evaluate("no => no.scrollTop = 320")
        alvo = linhas.nth(4)
        titulo = alvo.locator("h3").inner_text()
        alvo.get_by_role("button", name="Aprovar").tap()
        self.assertEqual(corpo.evaluate("no => no.scrollTop"), 320)
        rota, resposta = atrasada[0]
        rota.fulfill(response=resposta)
        expect(pagina.get_by_role("button", name="Aprovadas (2)")).to_be_visible()
        expect(linhas.filter(has_text=titulo)).to_have_count(0)
        with pagina.expect_response(
            lambda r: r.url.endswith("/ideias") and r.request.post_data_json["acao"] == "desfazer"
        ) as volta:
            pagina.get_by_role("button", name="Desfazer").tap()
        self.assertTrue(volta.value.ok)
        expect(linhas.filter(has_text=titulo)).to_have_count(1)
        pedido = {"acao": "listar", "fila": True}
        expect(pagina.get_by_role("button", name="Aprovadas (1)")).to_be_visible()
        self.assertEqual(len(ideias.consultar(caixa.pasta, pedido)["aprovada"]), 1)

    def test_fila_de_200_em_tela_de_390(self):
        caixa = Caixa()
        caixa.setUp()
        self.addCleanup(caixa.doCleanups)
        url = caixa.ligar()
        for n in range(200):
            ideias.anotar(caixa.pasta, f"Ideia inventada {n:03}")
        with (
            patch.object(dono, "e_o_dono", return_value=True),
            patch.object(toque, "relogio_ligado", return_value=False),
            patch.object(conectar, "conectado", return_value=False),
            sync_playwright() as pw,
        ):
            browser = pw.webkit.launch()
            pagina = self._abrir(browser, url)
            navegacoes = []
            pagina.on("framenavigated", lambda frame: navegacoes.append(frame))
            self._sequencia(pagina)
            self._falha_e_consulta(pagina, caixa)
            self._consulta_atrasada_e_volta_da_aprovacao(pagina, caixa)
            self.assertEqual(navegacoes, [])
            browser.close()
