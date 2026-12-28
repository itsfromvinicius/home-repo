from scripts.posts_x.test_responder import ComRascunhos
from scripts.posts_x.test_tela_pagina import CELULAR, PC, Tela


class Responderam(Tela):
    item, escrever = ComRascunhos.item, ComRascunhos.escrever
    recebido, escrever_responderam = (
        ComRascunhos.recebido,
        ComRascunhos.escrever_responderam,
    )

    def conferir(self, aparelho):
        self.pagina.set_viewport_size(aparelho["viewport"])
        self.pagina.context.route("https://x.com/**", lambda rota: rota.fulfill(body="X de teste"))
        comum = "A prateleira de cerâmica ficou torta."
        self.escrever(self.item("1", 1, texto=comum))
        self.escrever_responderam(
            self.recebido("2", texto="Quanto tempo levou?", reply="Meia hora.", publicado_em="2026-02-01T10:00:00Z"),
            self.recebido(
                "3",
                texto="A argila azul seca rápido?",
                reply="",
                mencao_no_fio=True,
                publicado_em="2026-03-01T10:00:00Z",
            ),
        )
        self.abrir()
        modulo = "responder.mjs"
        with self.pagina.expect_response(lambda r: r.url.endswith(f"/{modulo}")) as resposta:
            self.pagina.click('.abas a[href="responder.html"]')
        self.assertTrue(resposta.value.ok)
        self.ve("#app h2", "Responderam a você")
        self.assertEqual(
            self.pagina.locator("article").evaluate_all("a => a.map(i => i.dataset.id)"),
            ["2", "3", "1"],
        )
        self.ve('article[data-id="2"] .acima', "Usei uma forma menor.")
        self.ve('article[data-id="2"] .dele', "Quanto tempo levou?")
        self.ve('article[data-id="2"]', "Resposta direta")
        self.ve('article[data-id="3"] .dele', "A argila azul seca rápido?")
        self.ve('article[data-id="3"]', "Menção no mesmo fio")
        self.assertFalse(self.pagina.locator('article[data-id="3"] .ver-escrita').is_visible())
        self.assertEqual(self.pagina.evaluate("document.documentElement.scrollWidth - innerWidth"), 0)
        self.pagina.locator("#responderam").scroll_into_view_if_needed()
        self.foto(f"responderam-{aparelho['viewport']['width']}")
        with self.pagina.expect_popup() as aberta:
            self.pagina.click('article[data-id="2"] .abrir')
        aberta.value.close()
        self.pagina.click('article[data-id="2"] [data-a="postei"]')
        self.pagina.wait_for_selector('article[data-id="2"]', state="detached")
        self.pagina.click('article[data-id="3"] .nao')
        self.pagina.wait_for_selector("#responderam", state="detached")
        self.ve("article .dele", comum)

    def test_390_px(self):
        self.conferir(CELULAR)


class ResponderamPC(Tela):
    APARELHO = PC
    item, escrever = ComRascunhos.item, ComRascunhos.escrever
    recebido, escrever_responderam = (
        ComRascunhos.recebido,
        ComRascunhos.escrever_responderam,
    )
    conferir = Responderam.conferir

    def test_pc(self):
        self.conferir(PC)
