import os
import sys
import threading
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch


def abrir(caso, origem):
    from playwright.sync_api import sync_playwright

    motor = caso.enterContext(sync_playwright())
    navegador = motor.webkit.launch()
    caso.addCleanup(navegador.close)
    tela = navegador.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    tela.set_default_timeout(8000)
    tela.on("pageerror", lambda erro: caso.erros.append(str(erro)))
    limitar(tela.context, origem, caso.erros)
    tela.on("request", caso.registrar)
    tela.goto(origem)
    print("WebKit abriu", tela.url)
    return tela


def decisoes():
    from scripts.test_crew_decisoes import DecisoesCase

    class Celular(DecisoesCase):
        def setUp(self):
            navegadores = os.environ.get("PLAYWRIGHT_BROWSERS_PATH", str(Path.home() / ".cache/ms-playwright"))
            super().setUp()
            os.environ["PLAYWRIGHT_BROWSERS_PATH"] = navegadores
            self.primeira = self.perguntar("Usar o fundo azul?")
            self.segunda = self.perguntar("Manter o título?")
            servidor = self.crew.module("crew_decisoes_servidor").montar(0, ["http://127.0.0.1"])
            self.addCleanup(servidor.server_close)
            origem = f"http://127.0.0.1:{servidor.server_port}"
            servidor.origens = frozenset([origem])
            threading.Thread(target=servidor.serve_forever, daemon=True).start()
            self.addCleanup(servidor.shutdown)
            self.erros = []
            self.envios = []
            self.tela = abrir(self, origem)

        def registrar(self, pedido):
            if pedido.url.endswith(("/api/responder", "/api/pular")):
                self.envios.append((pedido.url.split("/")[-1], pedido.post_data_json["id"]))

        def foto(self, passo, titulo):
            self.tela.get_by_role("heading", name=titulo, exact=True).wait_for()
            self.tela.wait_for_timeout(400)
            self.assertEqual(self.tela.evaluate("document.documentElement.scrollWidth"), 390)
            self.tela.screenshot(path=Path(os.environ["FOTOS_DA_TELA"]) / f"{passo}.png", full_page=True)
            print(passo, titulo)

        def conferir(self):
            dados = self.crew.decisions()
            voto, pulada = dados[self.primeira], dados[self.segunda]
            self.assertEqual((voto["status"], voto["answer"], voto["opcao"]), ("answered", "Não", "Não"))
            self.assertEqual((pulada["status"], pulada["depois"]), ("open", 1))
            for campo in ("answer", "opcao", "answered_at", "entrega", "nao_sei_at"):
                self.assertIsNone(pulada.get(campo), campo)
            self.assertEqual(self.faltam(), [self.segunda])
            self.assertEqual(self.envios, [("responder", self.primeira), ("pular", self.segunda)])
            print(self.envios, voto["answer"], pulada["status"], pulada["depois"])

        def responder_e_pular(self):
            self.foto("01-antes", "Usar o fundo azul?")
            self.tela.locator('[data-opcao="Não"]').click()
            self.foto("02-respondi", "Manter o título?")
            self.tela.locator("#guardado .passo", has_text="Salva").wait_for()
            self.tela.get_by_role("button", name="Depois").click()
            self.foto("03-pulei", "Recebido: Não")
            self.conferir()
            self.tela.get_by_role("button", name="Ver as que deixei para depois (1)").click()
            self.foto("04-voltei", "Manter o título?")
            self.tela.reload()
            self.foto("05-recarreguei", "Manter o título?")
            self.assertEqual(self.tela.inner_text("#conta"), "1 de 1")
            self.conferir()
            self.assertEqual(self.levados, [])
            futuro = self.d.agora() + timedelta(seconds=self.d.GRACA_S + 1)
            with patch.object(self.d, "agora", return_value=futuro):
                self.d.rodada()
                self.d.rodada()
            self.assertEqual(self.levados, [(self.primeira, "Não")])
            self.assertEqual(self.crew.decisions()[self.primeira]["entrega"], "feita")
            self.assertEqual(self.erros, [])
            print("Entregue ao agente de teste:", self.levados)

    return Celular("responder_e_pular")


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_prova import limitar, main

    main(decisoes)
