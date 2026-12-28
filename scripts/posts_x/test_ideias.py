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
