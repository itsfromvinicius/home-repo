import os
import sys
import threading
import time
from pathlib import Path

from scripts.test_crew_decisoes import DecisoesCase

LARGURAS = (390, 1280)
PASSAGEM_MS = 450
LENTA_S = 2
PEDIDO_CORTADO_NO_WEBKIT = " due to access control checks."
CASOS = (
    "texto-enorme",
    "lista-vazia",
    "lista-cheia",
    "clique-duplo",
    "rede-lenta",
    "rede-caida",
    "voltar-no-meio",
)
ENORME = "palavra-sem-fim-" * 60
TEXTOS_CORTADOS = """(largura) => {
  const textos = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const cortados = [];
  const deProposito = (peca) => {
    for (let p = peca; p; p = p.parentElement) {
      const estilo = getComputedStyle(p);
      if (estilo.textOverflow === "ellipsis" || /auto|scroll/.test(estilo.overflowX)) return true;
    }
    return false;
  };
  while (textos.nextNode()) {
    const texto = textos.currentNode;
    if (!texto.data.trim() || !texto.parentElement.checkVisibility()) continue;
    const faixa = document.createRange();
    faixa.selectNodeContents(texto);
    if (faixa.getBoundingClientRect().right > largura + 1 && !deProposito(texto.parentElement))
      cortados.push(texto.data.trim().slice(0, 60));
  }
  return cortados;
}"""


class Banca(DecisoesCase):
    defeitos = {}

    def __init__(self, caso, largura, pedido, limitar):
        super().__init__("rodar")
        self.caso, self.largura, self.limitar = caso, largura, limitar
        self.motor, self.plantar = pedido["motor"], pedido["plantar"]
        self.agora = "abrir o navegador"

    def id(self):
        return f"{self.caso}@{self.largura}"

    def setUp(self):
        navegadores = os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or str(Path.home() / ".cache/ms-playwright")
        self.pasta = Path(os.environ["FOTOS_DA_TELA"])
        super().setUp()
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = navegadores
        self.atraso, self.envios, self.erros, self.fotos = 0, [], [], 0
        self.servir()
        self.abrir_navegador()

    def servir(self):
        servidor = self.crew.module("crew_decisoes_servidor").montar(0, ["http://127.0.0.1"])
        self.addCleanup(servidor.server_close)
        self.casa = f"http://127.0.0.1:{servidor.server_port}"
        servidor.origens = frozenset([self.casa])
        servidor.RequestHandlerClass = self.porteiro(servidor.RequestHandlerClass)
        avisar = servidor.handle_error

        def erro_do_servidor(pedido, de_onde):
            if not isinstance(sys.exc_info()[1], ConnectionError):
                avisar(pedido, de_onde)

        servidor.handle_error = erro_do_servidor
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
        self.addCleanup(servidor.shutdown)

    def porteiro(self, base):
        banca = self

        class Lento(base):
            def do_GET(self):
                time.sleep(banca.atraso)
                super().do_GET()

            def do_POST(self):
                banca.envios.append(self.path)
                time.sleep(banca.atraso)
                super().do_POST()

        return Lento

    def abrir_navegador(self):
        try:
            from playwright.sync_api import sync_playwright

            motor = self.enterContext(sync_playwright())
            navegador = getattr(motor, self.motor).launch()
        except Exception as erro:
            self.skipTest(f"{self.motor} não abriu: {' '.join(str(erro).split())[:200]}")
        self.addCleanup(navegador.close)
        celular = self.largura < 600
        self.tela = navegador.new_page(
            viewport={"width": self.largura, "height": 844}, is_mobile=celular, has_touch=celular
        )
        self.tela.set_default_timeout(8000)
        self.tela.on("pageerror", lambda erro: self.anotar_erro(str(erro)))
        self.limitar(self.tela.context, self.casa, self.erros)
        self.plantar_defeito()

    def anotar_erro(self, texto):
        da_copia = self.casa.removeprefix("http://") in texto
        if not (da_copia and texto.endswith(PEDIDO_CORTADO_NO_WEBKIT)):
            self.erros.append(texto)

    def plantar_defeito(self):
        if not self.plantar:
            return
        arquivo, extra = self.defeitos[self.plantar]

        def trocar(rota):
            resposta = rota.fetch()
            rota.fulfill(response=resposta, body=resposta.text() + extra)

        self.tela.context.route(f"{self.casa}/{arquivo}", trocar)

    def rodar(self):
        try:
            getattr(self, self.caso.replace("-", "_"))()
            self.assertEqual(self.erros, [], "erro da página ou pedido fora da cópia")
        except Exception:
            self.retratar(f"FALHOU-{self.id()}")
            raise

    def retratar(self, nome):
        self.tela.screenshot(path=self.pasta / f"{nome}.png", full_page=True)

    def passo(self, nome):
        self.agora = nome

    def fotografar(self):
        self.tela.wait_for_timeout(PASSAGEM_MS)
        self.fotos += 1
        self.retratar(f"{self.id()}-{self.fotos:02d}")

    def conferir_tela(self):
        self.fotografar()
        largura = self.tela.evaluate("document.documentElement.scrollWidth")
        self.assertLessEqual(largura, self.largura, f"a página mede {largura} px numa tela de {self.largura} px")
        cortados = self.tela.evaluate(TEXTOS_CORTADOS, self.largura)
        self.assertEqual(cortados, [], "texto cortado na borda direita da tela")

    def ver(self, texto):
        self.tela.get_by_text(texto).first.wait_for()

    def abrir(self, caminho="/"):
        self.tela.goto(self.casa + caminho)
