import hashlib
import json
import os
import sys
import unittest
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

TELAS = Path(__file__).with_name("telas")
BASE = "http://prova.local/app/"
TIPOS = {
    ".html": "text/html; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".woff2": "font/woff2",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".webmanifest": "application/manifest+json",
}
CELULAR = {"viewport": {"width": 390, "height": 844}, "has_touch": True, "is_mobile": True, "device_scale_factor": 2}
MESA = {
    "caminhos": [],
    "caminho_padrao": "",
    "agora": "2026-12-27T18:00:00+01:00",
    "fuso": "",
    "responder": 0,
    "aviso_responder": None,
    "automatico": {"ligado": False, "parado": False, "conectado": "exemplo", "um_toque": True, "relogio": True},
    "sugestao_hora": "12:00",
    "posts": [],
}
PENDENTES = [
    {
        "pedido": f"exemplo-{n}",
        "tipo": "quote" if n == 5 else "reply",
        "versao": 1,
        "texto": f"Exemplo inventado {n}. " + "Uma caixa azul muda de cor. " * 6 + f"\nFim do exemplo {n}.",
        "truncado": n == 4,
        "estado": "pendente",
        "revisado": True,
    }
    for n in range(1, 6)
]
FIO = {
    "partes": [{"blocos": [f"Invented part {n}.", f"End {n}."], "pt": [f"Parte {n}.", f"Fim {n}."]} for n in range(5)]
}
SEM_ESTOURO = "document.documentElement.scrollWidth - innerWidth"


class Troca:
    APARELHO = CELULAR

    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        cls.addClassCleanup(cls.playwright.stop)
        cls.navegador = cls.playwright.webkit.launch()
        cls.addClassCleanup(cls.navegador.close)

    def setUp(self):
        self.eh_dono = True
        self.envios, self.erros, self.fora, self.servidos = [], [], [], {}
        contexto = self.navegador.new_context(service_workers="block", **self.APARELHO)
        self.addCleanup(self.registrar)
        self.addCleanup(contexto.close)
        contexto.route("**/*", self.responder)
        self.pagina = contexto.new_page()
        self.pagina.set_default_timeout(10_000)
        self.pagina.on("pageerror", lambda erro: self.erros.append(str(erro)))

    def responder(self, rota):
        pedido = rota.request
        if not pedido.url.startswith(BASE):
            self.fora.append(pedido.url)
            return rota.abort()
        nome = pedido.url.removeprefix(BASE).split("?")[0] or "index.html"
        if pedido.method != "GET":
            self.envios.append(nome)
            return self.json(rota, FIO if nome == "ideias" and self.eh_dono else {}, 200 if self.eh_dono else 403)
        if nome == "dados.json":
            return self.json(rota, MESA)
        if nome == "responder.json":
            extra = {"pendentes": PENDENTES} if self.eh_dono else {}
            return self.json(rota, {"itens": [], "falha": False, "aviso": None} | extra)
        arquivo = TELAS / nome
        if "/" in nome or arquivo.suffix not in TIPOS or not arquivo.is_file():
            self.fora.append(nome)
            return rota.fulfill(status=404, body="")
        corpo = arquivo.read_bytes()
        self.servidos[nome] = hashlib.sha256(corpo).hexdigest()
        return rota.fulfill(body=corpo, content_type=TIPOS[arquivo.suffix])

    def json(self, rota, dados, status=200):
        rota.fulfill(status=status, body=json.dumps(dados), content_type="application/json")

    def registrar(self):
        for nome, soma in sorted(self.servidos.items()):
            sys.stderr.write(f"servido {self.APARELHO['viewport']['width']} telas/{nome} {soma}\n")

    def abrir(self):
        self.pagina.goto(BASE)
        self.pagina.wait_for_selector(".mesa, .acabou")

    def foto(self, nome):
        pasta = os.environ.get("FOTOS_DA_TELA")
        if pasta:
            Path(pasta).mkdir(parents=True, exist_ok=True)
            self.pagina.wait_for_timeout(350)
            self.pagina.screenshot(path=f"{pasta}/{nome}-{self.APARELHO['viewport']['width']}.png")

    def acionar(self, seletor):
        if self.APARELHO.get("has_touch"):
            self.pagina.tap(seletor)
        else:
            self.pagina.click(seletor)

    def ir_ao_responder(self):
        self.acionar('.abas a[href="responder.html"]')
        self.pagina.wait_for_selector("#sem-alvo")

    def conferir_pendentes(self):
        textos = self.pagina.locator("#sem-alvo .texto")
        self.assertEqual(textos.all_inner_texts(), [p["texto"] for p in PENDENTES])
        for n in range(5):
            textos.nth(n).scroll_into_view_if_needed()
            self.assertTrue(textos.nth(n).is_visible())
            self.assertTrue(textos.nth(n).evaluate("e => e.scrollHeight <= e.clientHeight + 1"))
        self.assertEqual(self.pagina.locator("#sem-alvo :text('Captura incompleta')").count(), 1)
        self.assertEqual(self.pagina.locator("#sem-alvo :is(button, a, input, textarea, select)").count(), 0)
        self.assertEqual(self.pagina.evaluate(SEM_ESTOURO), 0)

    def test_responder_mostra_cinco_pendentes_sem_acoes_e_reabre(self):
        self.abrir()
        for volta in (1, 2):
            self.ir_ao_responder()
            self.conferir_pendentes()
            self.foto(f"troca-responder-{volta}")
            self.acionar('.abas a[href="./"]')
            self.pagina.wait_for_selector(".mesa, .acabou")
        self.assertEqual((self.envios, self.erros, self.fora), ([], [], []))

    def test_outras_ideias_abre_o_fio_e_descarta_ao_fechar(self):
        self.abrir()
        for volta in (1, 2):
            self.acionar("#outras")
            self.pagina.wait_for_selector("#ideias article")
            artigos = self.pagina.locator("#ideias article")
            self.assertEqual(artigos.count(), 5)
            for n, parte in enumerate(FIO["partes"]):
                artigos.nth(n).scroll_into_view_if_needed()
                texto = artigos.nth(n).inner_text()
                for trecho in parte["blocos"] + parte["pt"]:
                    self.assertIn(trecho, texto)
            self.assertEqual(self.pagina.locator("#ideias button").count(), 1)
            self.assertEqual(self.pagina.evaluate(SEM_ESTOURO), 0)
            self.assertTrue(
                self.pagina.evaluate("(m => m.scrollWidth <= m.clientWidth)(document.querySelector('#ideias'))")
            )
            self.foto(f"troca-fio-{volta}")
            self.acionar("#ideias header button")
            self.pagina.wait_for_selector("#ideias", state="hidden")
            self.assertEqual(artigos.count(), 0)
        self.assertEqual((self.envios, self.erros, self.fora), (["ideias", "ideias"], [], []))

    def test_quem_nao_e_o_dono_nao_recebe_pendentes_nem_fio(self):
        self.eh_dono = False
        self.abrir()
        self.acionar("#outras")
        self.pagina.wait_for_selector("#ideias div:has-text('Não há fio disponível')")
        self.assertEqual(self.pagina.locator("#ideias article").count(), 0)
        self.foto("troca-negado")
        self.acionar("#ideias header button")
        self.acionar('.abas a[href="responder.html"]')
        self.pagina.wait_for_selector("#app > *")
        self.assertEqual(self.pagina.locator("#sem-alvo").count(), 0)
        self.assertNotIn("Exemplo inventado", self.pagina.inner_text("body"))
        self.assertEqual((self.envios, self.erros, self.fora), (["ideias"], [], []))


@unittest.skipUnless(sync_playwright, "playwright não instalado: roda no CI")
class TrocaNoCelular(Troca, unittest.TestCase):
    pass


@unittest.skipUnless(sync_playwright, "playwright não instalado: roda no CI")
class TrocaNoPC(Troca, unittest.TestCase):
    APARELHO = {"viewport": {"width": 1440, "height": 844}}
