import json
from typing import ClassVar

from scripts.posts_x import responder
from scripts.posts_x.test_responder import ComRascunhos
from scripts.posts_x.test_tela_pagina import CELULAR, Tela


class AvisoPendente(Tela):
    APARELHO: ClassVar = {**CELULAR, "service_workers": "block"}
    item, escrever = ComRascunhos.item, ComRascunhos.escrever

    def test_so_marca_como_visto_ao_mostrar_o_cartao(self):
        self.escrever(self.item("1", 2))
        self.abrir()
        self.pagina.click('.abas a[href="responder.html"]')
        campo = self.pagina.locator('article[data-id="1"] textarea').first
        campo.fill("Edição em curso")
        self.escrever(self.item("1", 2), self.item("2", 1))
        arquivo = self.pasta.parent / responder.PASTA / "aviso.json"
        arquivo.write_text(json.dumps({"quando": "novo", "ids": ["2"]}), encoding="utf-8")
        lido = responder.dados(self.pasta)
        lido["pendentes"] = [{"tipo": "reply", "texto": "Outro pedido."}]
        self.pagina.route("**/responder.json", lambda rota: rota.fulfill(json=lido))
        reler = "document.dispatchEvent(new Event('visibilitychange'))"
        self.pagina.evaluate(reler)
        self.ve("#sem-alvo", "Outro pedido.")
        self.assertEqual(self.pagina.locator("article").count(), 1)
        self.assertTrue(campo.evaluate("e => e === document.activeElement"))
        self.assertEqual(campo.input_value(), "Edição em curso")

        posts = self.contexto.new_page()
        posts.goto(f"http://127.0.0.1:{self.servidor.server_port}/app/")
        posts.wait_for_selector(".mesa, .acabou")
        faixa = posts.locator(".faixa.novos")
        self.assertEqual(faixa.count(), 1)
        self.assertIn("1 post novo", faixa.inner_text())

        self.pagina.bring_to_front()
        campo.blur()
        self.pagina.evaluate(reler)
        self.pagina.wait_for_selector('article[data-id="2"]')
        self.assertEqual(campo.input_value(), "Edição em curso")
        posts.reload()
        posts.wait_for_selector(".mesa, .acabou")
        self.assertEqual(faixa.count(), 0)
