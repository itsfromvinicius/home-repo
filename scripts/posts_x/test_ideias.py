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

from scripts.posts_x import app, conectar, dono, fila, ideias, toque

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
        ident = ideias.anotar(self.pasta, "Minha ideia")
        antes = ideias._ler(self.pasta)
        self.assertEqual(ideias.anotar(self.pasta, " minha  IDEIA\n"), ident)
        self.assertEqual(ideias._ler(self.pasta), antes)
        self.guardar({ident: {"texto": "minha ideia", "dono": False, "data": "2026", "rascunho": ["Parte"]}})
        ideias.anotar(self.pasta, "Minha ideia")
        self.assertEqual(
            ideias.consultar(self.pasta, {"acao": "abrir", "id": ident}),
            {"texto": "Minha ideia", "rascunho": ["Parte"]},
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
        for acao in ("listar", "abrir", "recusar"):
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
    def _abrir(self, browser, largura, url):
        pagina = browser.new_page(viewport={"width": largura, "height": 844}, service_workers="block")
        pagina.goto(url)
        pagina.get_by_role("button", name="Outras ideias").click()
        expect(pagina.get_by_text("1–20 de 200", exact=True)).to_be_visible(timeout=3000)
        return pagina

    def _decidir(self, pagina, filtro, largura):
        linhas = pagina.locator("#ideias li button")
        expect(linhas).to_have_count(20)
        expect(linhas.first).to_have_text(filtro + " · Sua ideia", timeout=9000)
        pasta = os.environ.get("FOTOS_IDEIAS")
        if pasta:
            pagina.screenshot(path=Path(pasta) / f"ideias-{largura}.png")
        linhas.first.click()
        expect(pagina.get_by_text(filtro, exact=True)).to_be_visible()
        pagina.get_by_role("button", name="Recusar ideia").click()
        expect(pagina.get_by_text("1–20 de 200", exact=True)).to_be_visible()
        expect(pagina.get_by_text(filtro, exact=False)).to_have_count(0)
        pagina.get_by_role("button", name="Próximas ideias").click()
        expect(pagina.get_by_text("21–40 de 200", exact=True)).to_be_visible()
        expect(linhas).to_have_count(20)

    def test_lista_200_sem_recarregar_em_celular_e_desktop(self):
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
            for largura in (390, 1440):
                with self.subTest(largura=largura):
                    pagina = self._abrir(browser, largura, url)
                    navegacoes = []
                    pagina.on("framenavigated", lambda frame, eventos=navegacoes: eventos.append(frame))
                    filtro = f"Ideia que acabou de chegar {largura}"
                    comando(caixa.pasta, "ideia", "--", filtro)
                    self._decidir(pagina, filtro, largura)
                    self.assertEqual(navegacoes, [])
                    pagina.close()
            browser.close()
