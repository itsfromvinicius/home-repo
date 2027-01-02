from scripts.posts_x.test_responder import ComRascunhos
from scripts.posts_x.test_tela_pagina import Tela

UM, DOIS, TRES = (f"200600000000000000{n}" for n in (1, 2, 3))
ALTO = "\n\n".join(f"Parágrafo {n} sobre agentes que rodam a noite inteira." for n in range(20))
TELAS = ((390, 844), (320, 568))

NA_TELA = """() => {
  const app = document.querySelector('#app').getBoundingClientRect();
  return [...document.querySelectorAll('article')].filter((a) => {
    const r = a.getBoundingClientRect();
    return r.height && Math.min(r.bottom, app.bottom) - Math.max(r.top, app.top) > 2;
  }).map((a) => a.dataset.id);
}"""
DENTRO = """(e) => {
  const r = e.getBoundingClientRect(), x = r.x + r.width / 2;
  const livre = (y) => e.contains(document.elementFromPoint(x, y));
  return r.top >= 0 && r.bottom <= innerHeight + 0.5 && livre(r.top + 3) && livre(r.bottom - 3);
}"""
MIUDOS = """() => [...document.querySelectorAll('a, button, summary, textarea')]
  .map((e) => [e.textContent.trim(), e.getBoundingClientRect()])
  .filter(([, r]) => r.height && (r.height < 44 || r.width < 44)).map(([t]) => t)"""
SOBRA = """() => Math.max(document.documentElement.scrollWidth - innerWidth,
  ...[...document.querySelectorAll('#app, .ler, .rodape')].map((e) => e.scrollWidth - e.clientWidth))"""


class UmPorTela(Tela):
    APARELHO = {**Tela.APARELHO, "service_workers": "block"}
    item, escrever, anotado = ComRascunhos.item, ComRascunhos.escrever, ComRascunhos.anotado

    def setUp(self):
        super().setUp()
        self.escrever(
            self.item(UM, 1, texto=ALTO),
            self.item(DOIS, 2, texto="O segundo post."),
            self.item(TRES, 3, texto="O terceiro post."),
        )
        self.abrir()
        self.pagina.click('.abas a[href="responder.html"]')
        self.pagina.wait_for_selector("article")

    def na_tela(self, *ids):
        self.pagina.wait_for_function(f"ids => JSON.stringify(({NA_TELA})()) === JSON.stringify(ids)", arg=list(ids))

    def deslizar(self):
        self.pagina.evaluate("document.querySelector('#app').scrollBy(0, document.querySelector('#app').clientHeight)")

    def artigo(self, numero, resto=""):
        return self.pagina.locator(f'article[data-id="{numero}"] {resto}')

    def dentro(self, numero, seletor):
        return self.artigo(numero, seletor).evaluate(DENTRO)

    def test_um_post_por_tela_com_a_resposta_no_pe_nos_dois_tamanhos(self):
        for largura, altura in TELAS:
            with self.subTest(largura=largura):
                self.pagina.set_viewport_size({"width": largura, "height": altura})
                self.pagina.reload()
                self.na_tela(UM)
                self.assertTrue(self.dentro(UM, '[data-tipo="reply"] textarea'))
                self.assertTrue(self.dentro(UM, '[data-tipo="reply"] .abrir'))
                self.assertEqual(self.pagina.evaluate(MIUDOS), [])
                self.assertEqual(self.pagina.evaluate(SOBRA), 0)
                self.foto("paginas-alto")
                self.deslizar()
                self.na_tela(DOIS)
                self.assertTrue(self.dentro(DOIS, '[data-tipo="reply"] .abrir'))
                self.foto("paginas-segundo")

    def test_post_mais_alto_que_a_tela_se_le_inteiro_sem_a_resposta_cobrir(self):
        self.pagina.set_viewport_size({"width": 320, "height": 568})
        ler = self.artigo(UM, ".ler")
        self.assertGreater(ler.evaluate("e => e.scrollHeight - e.clientHeight"), 100)
        self.assertGreater(ler.evaluate("e => e.clientHeight"), 150)
        ler.evaluate("e => { e.scrollTop = e.scrollHeight; }")
        self.assertTrue(self.dentro(UM, ".ver"))
        fim = ler.evaluate("e => e.getBoundingClientRect().bottom")
        self.assertLessEqual(fim, self.artigo(UM, ".rodape").evaluate("e => e.getBoundingClientRect().top") + 0.5)

    def test_com_o_teclado_aberto_campo_e_botao_continuam_visiveis(self):
        for largura, altura, sobra in ((390, 844, 450), (320, 568, 300)):
            with self.subTest(largura=largura):
                self.pagina.set_viewport_size({"width": largura, "height": altura})
                self.pagina.reload()
                self.na_tela(UM)
                self.deslizar()
                self.na_tela(DOIS)
                self.artigo(DOIS, '[data-ver="quote"]').click()
                self.artigo(DOIS, '[data-tipo="quote"] textarea').click()
                self.pagina.set_viewport_size({"width": largura, "height": sobra})
                self.pagina.wait_for_selector("body.teclado")
                self.na_tela(DOIS)
                self.assertTrue(self.dentro(DOIS, '[data-tipo="quote"] textarea'))
                self.assertTrue(self.dentro(DOIS, '[data-tipo="quote"] .copiar'))
                self.foto("paginas-teclado")
                self.pagina.evaluate("document.activeElement.blur()")
                self.pagina.set_viewport_size({"width": largura, "height": altura})
                self.pagina.wait_for_selector("body:not(.teclado)")

    def test_teclado_que_so_encolhe_a_area_visivel_deixa_campo_e_botao_nela(self):
        self.pagina.add_init_script(
            """const visivel = Object.assign(new EventTarget(), { height: innerHeight });
            Object.defineProperty(window, 'visualViewport', { value: visivel });
            window.teclado = (altura) => { visivel.height = altura; visivel.dispatchEvent(new Event('resize')); };"""
        )
        fim = "e => e.getBoundingClientRect().bottom"
        for largura, altura, sobra in ((390, 844, 450), (320, 568, 300), (320, 568, 240)):
            with self.subTest(largura=largura, sobra=sobra):
                self.pagina.set_viewport_size({"width": largura, "height": altura})
                self.pagina.reload()
                self.na_tela(UM)
                self.deslizar()
                self.na_tela(DOIS)
                self.artigo(DOIS, '[data-tipo="reply"] textarea').click()
                self.pagina.evaluate("altura => teclado(altura)", sobra)
                self.assertTrue(self.dentro(DOIS, '[data-tipo="reply"] textarea'))
                self.assertTrue(self.dentro(DOIS, '[data-tipo="reply"] .abrir'))
                self.assertLessEqual(self.artigo(DOIS, '[data-tipo="reply"] .abrir').evaluate(fim), sobra)

    def reler(self):
        with self.pagina.expect_response("**/responder.json"):
            self.pagina.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        self.pagina.wait_for_timeout(200)

    def test_mudar_de_post_e_reler_a_lista_guardam_o_texto_e_o_lugar(self):
        self.artigo(UM, ".ler").evaluate("e => { e.scrollTop = 120; }")
        self.reler()
        self.assertEqual(self.artigo(UM, ".ler").evaluate("e => e.scrollTop"), 120)
        self.deslizar()
        self.na_tela(DOIS)
        self.artigo(DOIS, '[data-ver="quote"]').click()
        self.artigo(DOIS, '[data-tipo="quote"] textarea').fill("Texto no meio da edição")
        self.pagina.evaluate("document.activeElement.blur()")
        self.reler()
        self.na_tela(DOIS)
        self.assertEqual(self.artigo(DOIS, '[data-tipo="quote"] textarea').input_value(), "Texto no meio da edição")
        self.assertTrue(self.artigo(DOIS, '[data-tipo="quote"] textarea').is_visible())

    def test_reler_a_lista_guarda_o_lugar_em_quem_espera_o_comentario(self):
        lido = self.pagina.evaluate("fetch('responder.json').then(r => r.json())")
        pedido = {"versao": 1, "tipo": "reply", "truncado": False, "texto": "Um pedido. " * 30}
        lido["pendentes"] = [pedido | {"pedido": f"p{n}"} for n in range(6)]
        self.contexto.route("**/responder.json", lambda rota: rota.fulfill(json=lido))
        self.reler()
        self.na_tela(UM)
        self.pagina.evaluate("document.querySelector('#app').scrollTop = 1e6")
        self.na_tela()
        espera = self.pagina.locator("#sem-alvo")
        espera.evaluate("e => { e.scrollTop = 90; }")
        self.reler()
        self.assertEqual(self.pagina.evaluate(NA_TELA), [])
        self.assertEqual(espera.evaluate("e => e.scrollTop"), 90)
        lido["pendentes"] = []
        self.reler()
        self.na_tela(TRES)

    def test_desfazer_com_outro_texto_em_edicao_traz_o_post_na_hora(self):
        self.pagina.context.route("https://x.com/**", lambda rota: rota.fulfill(body="X de teste"))
        with self.pagina.expect_popup() as aberta:
            self.artigo(UM, '[data-tipo="reply"] .abrir').click()
        aberta.value.close()
        self.artigo(UM, '[data-tipo="reply"] [data-a="postei"]').click()
        self.na_tela(DOIS)
        campo = self.artigo(DOIS, '[data-tipo="reply"] textarea')
        campo.fill("Texto no meio da edição")
        self.pagina.locator('#aviso [data-a="desfazer"]').evaluate("b => b.click()")
        self.pagina.wait_for_timeout(500)
        self.assertEqual(self.pagina.evaluate(NA_TELA), [UM])
        self.assertEqual(campo.input_value(), "Texto no meio da edição")
        self.deslizar()
        self.na_tela(DOIS)
        self.reler()
        self.assertEqual(self.pagina.evaluate(NA_TELA), [DOIS])

    def campos(self, numero):
        return self.artigo(numero, ".rascunho").evaluate_all(
            "es => es.filter((e) => e.getClientRects().length).map((e) => e.dataset.tipo)"
        )

    def test_recarregar_mostra_o_postei_do_tipo_aberto_no_x(self):
        self.contexto.grant_permissions(["clipboard-read"])
        self.contexto.route("https://x.com/**", lambda rota: rota.fulfill(body="X de teste"))
        self.artigo(UM, '[data-ver="quote"]').click()
        self.artigo(UM, ".copiar").click()
        with self.pagina.expect_popup() as aberta:
            self.artigo(UM, '[data-tipo="quote"] .abrir').click()
        aberta.value.close()
        self.artigo(UM, '[data-tipo="quote"] [data-a="postei"]').wait_for()
        self.pagina.reload()
        self.na_tela(UM)
        self.assertEqual((self.campos(UM), self.campos(DOIS)), (["quote"], ["reply"]))
        self.assertTrue(self.dentro(UM, '[data-tipo="quote"] [data-a="postei"]'))
        self.foto("paginas-recarregado")
        self.artigo(UM, '[data-ver="reply"]').click()
        self.reler()
        self.assertEqual(self.campos(UM), ["reply"])

    def test_tipo_escolhido_que_saiu_da_lista_nao_esconde_o_campo(self):
        lido = self.pagina.evaluate("fetch('responder.json').then(r => r.json())")
        self.artigo(UM, '[data-ver="quote"]').click()
        del lido["itens"][0]["rascunhos"]["quote"]
        self.contexto.route("**/responder.json", lambda rota: rota.fulfill(json=lido))
        self.reler()
        self.assertEqual(self.campos(UM), ["reply"])

    def test_deitado_o_post_continua_legivel_e_o_botao_se_alcanca(self):
        self.pagina.set_viewport_size({"width": 568, "height": 320})
        ler = self.artigo(UM, ".ler")
        self.assertGreaterEqual(ler.evaluate("e => e.clientHeight"), 96)
        self.artigo(UM, ".rodape").evaluate("e => { e.scrollTop = e.scrollHeight; }")
        self.assertTrue(self.dentro(UM, '[data-tipo="reply"] .abrir'))

    def test_nao_serve_passa_ao_proximo_e_desfazer_volta_ao_post(self):
        self.deslizar()
        self.na_tela(DOIS)
        self.artigo(DOIS, ".nao").click()
        self.na_tela(TRES)
        self.pagina.context.route("https://x.com/**", lambda rota: rota.fulfill(body="X de teste"))
        with self.pagina.expect_popup() as aberta:
            self.artigo(TRES, '[data-tipo="reply"] .abrir').click()
        aberta.value.close()
        self.artigo(TRES, '[data-tipo="reply"] [data-a="postei"]').click()
        self.na_tela(UM)
        self.pagina.click('#aviso [data-a="desfazer"]')
        self.na_tela(TRES)
        self.assertEqual([linha["o_que"] for linha in self.anotado()], ["nao_serve", "usei", "postei", "desfazer"])
