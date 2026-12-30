import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

TEXTOS = {
    "titulo": "O quadrado azul",
    "youtube_descricao": "Um corte de teste.\nSem publicação.",
    "instagram_tiktok_facebook": "Uma cor para quatro redes.",
    "x": "Azul no X.",
}
RECADO = "Troque o título.\nMantenha o azul!"


def abrir(caso, envio):
    from playwright.sync_api import sync_playwright

    servidor = envio.servidor(caso.pasta, 0)
    caso.addCleanup(servidor.server_close)
    caso.assertFalse(servidor.real)
    servidor.avisar = caso.avisos.append
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    caso.addCleanup(servidor.shutdown)
    origem = f"http://127.0.0.1:{servidor.server_port}"
    motor = caso.enterContext(sync_playwright())
    navegador = motor.webkit.launch()
    caso.addCleanup(navegador.close)
    tela = navegador.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    tela.set_default_timeout(8000)
    tela.on("pageerror", lambda erro: caso.erros.append(str(erro)))
    limitar(tela.context, origem, caso.erros)
    tela.route(f"blob:{origem}/*", lambda rota: rota.continue_())
    tela.goto(origem)
    print("WebKit abriu", tela.url)
    return tela


class Corte(unittest.TestCase):
    def setUp(self):
        from scripts.posts_x import primeiro_envio

        self.envio = primeiro_envio
        self.pasta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.video = self.pasta / "azul.mp4"
        subprocess.run(
            ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=blue:s=180x320:d=3", "-c:v", "libx264", self.video],
            check=True,
        )
        self.envio.preparar(self.pasta, self.video, TEXTOS)
        self.erros, self.avisos = [], []
        self.tela = abrir(self, self.envio)

    def foto(self, passo, estado):
        self.tela.get_by_role("status").filter(has_text=estado).wait_for()
        self.assertEqual(self.tela.evaluate("document.documentElement.scrollWidth"), 390)
        self.tela.screenshot(path=Path(os.environ["FOTOS_DA_TELA"]) / f"{passo}.png", full_page=True)
        print(passo, self.tela.inner_text("#estado"))

    def clicar(self, nome, codigo):
        with self.tela.expect_response(lambda r: r.url.endswith("/responder")) as resposta:
            self.tela.get_by_role("button", name=nome, exact=True).click()
        self.assertEqual(resposta.value.status, codigo)

    def conferir_corte(self):
        self.tela.locator("[data-acao=aprovar]:enabled").wait_for()
        self.assertEqual(self.tela.inner_text("#titulo"), TEXTOS["titulo"])
        self.assertEqual(self.tela.inner_text("#descricao"), TEXTOS["youtube_descricao"])
        self.assertEqual(
            self.tela.locator("#outras h2").all_inner_texts(), ["Instagram, TikTok, Facebook e LinkedIn", "X"]
        )
        self.assertEqual(
            self.tela.locator("#outras p").all_inner_texts(), [TEXTOS["instagram_tiktok_facebook"], TEXTOS["x"]]
        )
        self.assertIn("sobe como não listado", self.tela.inner_text(".fatos"))
        self.assertIn("aprova só o texto", self.tela.inner_text(".fatos"))
        self.tela.locator("video").evaluate("v => { v.muted = true; return v.play(); }")
        self.tela.wait_for_function("document.querySelector('video').currentTime > 0.1")
        self.assertEqual(
            self.tela.locator("video").evaluate("v => { v.pause(); return [v.videoWidth, v.videoHeight]; }"), [180, 320]
        )
        self.tela.screenshot(path=Path(os.environ["FOTOS_DA_TELA"]) / "01-corte.png", full_page=True)

    def estado(self):
        return json.loads((self.pasta / "estado.json").read_text(encoding="utf-8"))

    def aprovar_e_desistir(self):
        self.conferir_corte()
        self.envio.preparar(self.pasta, self.video, TEXTOS | {"x": "Outra versão no X."})
        self.clicar("Aprovar vídeo e textos", 409)
        self.foto("02-desatualizado", "mudou")
        self.assertFalse(self.envio.ler(self.pasta)["aprovado"])
        self.assertEqual(self.avisos, [])
        self.assertEqual(self.tela.locator("#outras p").last.inner_text(), "Outra versão no X.")
        visto = self.envio.ler(self.pasta)["visto"]
        self.clicar("Aprovar vídeo e textos", 200)
        self.foto("03-aprovado", "Resposta guardada: Aprovar")
        self.tela.reload()
        self.foto("04-reaberto", "Resposta guardada: Aprovar")
        self.assertTrue(self.tela.locator(".sim").is_hidden())
        self.assertEqual(self.estado()["sim"], visto)
        self.tela.get_by_label("Quer mudar algo?").fill(RECADO)
        self.clicar("Não subir assim", 200)
        self.foto("05-desisti", "Resposta guardada: Não subir")
        self.tela.reload()
        self.tela.locator("[data-acao=aprovar]:enabled").wait_for()
        estado = self.estado()
        self.assertIsNone(estado["sim"])
        self.assertIsNone(estado["link"])
        self.assertEqual(estado["recado"], RECADO)
        self.assertNotEqual(self.envio.ler(self.pasta)["visto"], visto)
        self.assertEqual(len(self.avisos), 2)
        self.assertIn("APROVOU", self.avisos[0])
        self.assertTrue(self.avisos[1].endswith(RECADO))
        self.assertEqual(self.erros, [])
        print("Estado final:", estado, "Avisos locais:", self.avisos)


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_prova import limitar, main

    main(lambda: Corte("aprovar_e_desistir"))
