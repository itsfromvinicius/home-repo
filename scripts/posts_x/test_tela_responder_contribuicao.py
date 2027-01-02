import json

from scripts.posts_x import marcar, responder
from scripts.posts_x.test_responder import ComRascunhos
from scripts.posts_x.test_tela_pagina import CELULAR, Tela

FONTE = "https://x.com/perfil_teste/status/90"
FICHA = {"tipo": "reply", "motivo": "Conta a medição própria", "fonte": FONTE}


class Contribuicao(Tela):
    APARELHO = CELULAR
    item, escrever = ComRascunhos.item, ComRascunhos.escrever

    def montar(self, *fichas):
        self.pagina.context.route("https://x.com/**", lambda rota: rota.fulfill(body="X de teste"))
        self.escrever(
            *[
                self.item(str(n), n, texto=f"Exemplo sintético {n}", **({"contribuicao": ficha} if ficha else {}))
                for n, ficha in enumerate(fichas, 1)
            ]
        )
        meu = {"id": "90", "fonte": "x-meu", "data": marcar.agora_no_fuso(self.pasta).isoformat()}
        registro = self.pasta.parent / responder.PASTA / "meus-posts.jsonl"
        registro.write_text(json.dumps(meu | {"texto": "Teste", "link": FONTE}) + "\n", encoding="utf-8")
        self.abrir()
        self.pagina.click('.abas a[href="responder.html"]')
        self.pagina.wait_for_selector("article")

    def cartao(self, numero):
        return self.pagina.locator(f'article[data-id="{numero}"]')

    def abrir_no_x(self, numero):
        with self.pagina.expect_popup() as nova:
            self.cartao(numero).locator('[data-tipo="reply"] .abrir').click()
        nova.value.close()
        self.cartao(numero).locator('[data-a="postei"]').wait_for(state="attached")

    def demais_abertas(self):
        return self.pagina.locator("#demais-sugestoes").evaluate("d => d.open")

    def test_aberto_no_x_fica_a_vista_ate_postei_e_volta_ao_desfazer(self):
        self.montar(FICHA, FICHA, None)
        self.abrir_no_x("1")
        postei = self.cartao("1").locator('[data-a="postei"]')
        self.assertTrue(postei.is_visible())
        self.assertFalse(self.demais_abertas())

        postei.click()
        self.cartao("1").wait_for(state="detached")
        self.assertFalse(self.demais_abertas())
        self.pagina.click('[data-a="desfazer"]')
        postei.wait_for(state="visible")

        self.pagina.reload()
        postei.wait_for(state="visible")

    def test_acabando_os_destaques_as_demais_abrem_e_respeitam_quem_fecha(self):
        self.montar(FICHA, None, None)
        self.assertFalse(self.demais_abertas())
        self.abrir_no_x("1")
        self.assertTrue(self.cartao("1").locator('[data-a="postei"]').is_visible())
        self.cartao("1").locator(".nao").click()
        self.cartao("1").wait_for(state="detached")
        self.assertTrue(self.cartao("2").is_visible())

        self.pagina.click("#demais-sugestoes summary")
        with self.pagina.expect_response("**/responder.json"):
            self.pagina.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        self.pagina.wait_for_timeout(100)
        self.assertFalse(self.demais_abertas())

    def test_editar_o_rascunho_esconde_o_motivo_ate_o_texto_voltar(self):
        self.montar(FICHA, None)
        motivo = self.cartao("1").locator("[data-motivo]")
        caixa = self.cartao("1").locator('[data-tipo="reply"] textarea')
        original = caixa.input_value()
        self.assertTrue(motivo.is_visible())
        caixa.fill("Outro texto")
        self.assertFalse(motivo.is_visible())
        caixa.blur()
        with self.pagina.expect_response("**/responder.json"):
            self.pagina.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        self.pagina.wait_for_timeout(100)
        self.assertFalse(motivo.is_visible())
        self.cartao("1").locator('[data-tipo="reply"] textarea').fill(original)
        self.assertTrue(motivo.is_visible())
        self.pagina.click("#demais-sugestoes summary")
        self.cartao("2").locator('[data-tipo="reply"] textarea').fill("Sem motivo")
        self.assertEqual(self.cartao("2").locator('[data-tipo="reply"] .abrir').count(), 1)

    def test_deslizar_passa_dos_destaques_para_as_demais_uma_por_tela(self):
        self.montar(FICHA, None)
        deslizar = "document.querySelector('#app').scrollBy(0, document.querySelector('#app').clientHeight)"
        visto = """s => {
          const a = document.querySelector('#app').getBoundingClientRect();
          const r = document.querySelector(s).getBoundingClientRect();
          return r.height > 0 && r.top >= a.top - 1 && r.bottom <= a.bottom + 1;
        }"""
        self.pagina.evaluate(deslizar)
        self.pagina.wait_for_function(visto, arg="#demais-sugestoes summary")
        self.pagina.click("#demais-sugestoes summary")
        self.pagina.evaluate(deslizar)
        self.pagina.wait_for_function(visto, arg='article[data-id="2"]')

    def test_reler_com_um_destaque_so_nao_esconde_o_titulo(self):
        self.montar(FICHA, None)
        topo = "document.querySelector('#contribuicao').getBoundingClientRect().top"
        antes = self.pagina.evaluate(topo)
        for _ in range(2):
            with self.pagina.expect_response("**/responder.json"):
                self.pagina.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
            self.pagina.wait_for_timeout(200)
            self.assertEqual(self.pagina.evaluate(topo), antes)

    def test_demais_sugestoes_tem_alvo_de_toque_e_o_titulo_respira(self):
        self.montar(FICHA, None)
        self.assertGreaterEqual(self.pagina.locator("#demais-sugestoes summary").bounding_box()["height"], 44)
        respiro = self.pagina.locator("#contribuicao").evaluate("t => parseFloat(getComputedStyle(t).paddingTop)")
        self.assertGreaterEqual(respiro, 16)
