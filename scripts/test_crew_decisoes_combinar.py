import unittest

from scripts.test_crew_decisoes import PAGINA, DecisoesCase, ha
from scripts.test_crew_decisoes_navegador import ESPERA_MS, NavegadorCase

LONGAS = ("Responsabilidade", "Compatibilidade", "Desenvolvimento")
TRES = [dict(nome="Capa azul"), dict(nome="Título curto"), dict(nome="Nada disso")]
LINK = "https://github.com/itsfromvinicius/home-repo/issues/1222#issuecomment-8211201015"


class RespostaCombinada(DecisoesCase):
    def setUp(self):
        super().setUp()
        self.ident = self.perguntar(opcoes=TRES, recomendada="Capa azul")

    def gravada(self):
        return self.crew.decisions()[self.ident]

    def test_o_registro_guarda_as_marcadas_na_ordem_da_pergunta_e_a_observacao(self):
        feito = self.responder(self.ident, marcadas=["Título curto", "Capa azul"], texto="sem pressa")
        d = self.gravada()
        self.assertEqual((d["status"], d["marcadas"], d["opcao"]), ("answered", ["Capa azul", "Título curto"], None))
        self.assertEqual(d["answer"], "Marcou juntas: «Capa azul» e «Título curto». O dono acrescentou: sem pressa")
        self.assertEqual(feito["respondida"]["escolha"], "Capa azul + Título curto")
        self.assertEqual(feito["respondida"]["marcadas"], ["Capa azul", "Título curto"])

    def test_as_tres_podem_ser_marcadas(self):
        self.responder(self.ident, marcadas=[o["nome"] for o in TRES])
        self.assertEqual(self.gravada()["answer"], "Marcou juntas: «Capa azul» e «Título curto» e «Nada disso»")

    def test_desfazer_ou_trocar_por_uma_so_limpa_as_marcadas(self):
        self.responder(self.ident, marcadas=["Capa azul", "Título curto"])
        self.desfazer(self.ident)
        self.assertIsNone(self.gravada()["marcadas"])
        self.responder(self.ident, opcao="Nada disso")
        self.assertEqual((self.gravada()["answer"], self.gravada()["marcadas"]), ("Nada disso", None))

    def test_comentario_sozinho_nao_vira_escolha(self):
        self.responder(self.ident, texto="talvez as duas")
        self.assertEqual((self.gravada()["opcao"], self.gravada()["marcadas"]), (None, None))

    def test_combinacao_invalida_e_recusada_e_nada_e_gravado(self):
        casos = (
            [],
            ["Capa azul"],
            ["Capa azul", "Capa azul"],
            ["Capa azul", "Outra"],
            ["Capa azul", {}],
            ["Capa azul", "Título curto", "Outra"],
            ["Capa azul", "Título curto", "Capa azul"],
            "Capa azul",
        )
        for marcadas in casos:
            with self.subTest(marcadas=marcadas):
                self.recusa("marque duas ou mais", self.ident, marcadas=marcadas, texto="x")
        self.recusa("marque duas ou mais", self.ident, marcadas=["Capa azul", "Título curto"], opcao="Capa azul")
        self.assertEqual(self.gravada()["status"], "open")

    def test_com_a_pagina_fechada_as_opcoes_voltam_e_se_combinam(self):
        self.sessao(status="ended")
        ident = self.perguntar(opcoes=TRES, recomendada="Capa azul", pagina=PAGINA)
        self.mudar(ident, reaberta_at=ha(60))
        [cartao] = [c for c in self.d.lista()["faltam"] if c["id"] == ident]
        self.assertEqual((cartao["pagina"], len(cartao["opcoes"])), (None, 3))
        self.responder(ident, marcadas=["Capa azul", "Nada disso"])
        self.assertEqual(self.crew.decisions()[ident]["marcadas"], ["Capa azul", "Nada disso"])

    def test_sem_slide_o_recomendado_nao_se_combina(self):
        ident = self.ask("Seguimos?", para="dono", worker="t-job", recommend="Seguir")["id"]
        self.recusa("marque duas ou mais", ident, marcadas=["Fazer o recomendado", "Não fazer"], confirmado=True)

    def test_o_que_pede_aprovacao_nao_se_combina(self):
        opcoes = [dict(nome="Pagar", aprova=True), dict(nome="Não pagar", nada=True), dict(nome="Esperar", nada=True)]
        gasto = self.perguntar(opcoes=opcoes, recomendada="Pagar", tipo="gasto", efeito="Sai R$ 10.")
        self.recusa("marque duas ou mais", gasto, marcadas=["Não pagar", "Esperar"], confirmado=True)
        self.recusa("falta confirmar que você aprova gastar", gasto, opcao="Pagar", confirmado=1)


class CombinarNoCelular(NavegadorCase):
    def abrir(self, largura=390):
        tela = self.navegador.new_page(viewport=dict(width=largura, height=844), is_mobile=True, has_touch=True)
        tela.goto(self.casa)
        tela.get_by_role("heading", name="Seguimos?").wait_for(timeout=ESPERA_MS)
        tela.wait_for_timeout(500)
        return tela

    def opcao(self, tela, nome):
        return tela.locator('.opcao[data-opcao="%s"]' % nome)

    def test_envia_a_combinacao_com_observacao_em_uma_resposta_so(self):
        ident = self.perguntar(opcoes=TRES, recomendada="Capa azul")
        tela = self.abrir()
        envios = []
        tela.on("request", lambda r: envios.append(r.url) if r.url.endswith("/api/responder") else None)
        tela.get_by_role("button", name="Marcar várias").tap()
        enviar = tela.locator(".enviar-marcadas")
        self.opcao(tela, "Capa azul").tap()
        self.assertTrue(enviar.is_disabled())
        self.opcao(tela, "Título curto").tap()
        self.opcao(tela, "Nada disso").tap()
        self.opcao(tela, "Nada disso").tap()
        self.assertEqual(self.opcao(tela, "Capa azul").get_attribute("aria-pressed"), "true")
        self.assertEqual(self.opcao(tela, "Nada disso").get_attribute("aria-pressed"), "false")
        self.assertEqual((envios, self.crew.decisions()[ident]["status"]), ([], "open"))
        enviar.tap()
        tela.locator("#folha textarea").fill("sem pressa")
        with tela.expect_response("**/api/responder", timeout=ESPERA_MS):
            tela.locator("#folha-enviar").tap()
        tela.get_by_role("heading", name="Recebido: Capa azul + Título curto").wait_for(timeout=ESPERA_MS)
        d = self.crew.decisions()[ident]
        self.assertEqual(d["marcadas"], ["Capa azul", "Título curto"])
        self.assertIn("O dono acrescentou: sem pressa", d["answer"])
        self.assertEqual(len(envios), 1)
        tela.wait_for_timeout(500)
        tela.get_by_role("button", name="Trocar: Seguimos?").tap()
        tela.wait_for_timeout(500)
        tela.get_by_role("button", name="Marcar várias").tap()
        self.assertEqual(self.opcao(tela, "Título curto").get_attribute("aria-pressed"), "true")

    def test_o_toque_simples_responde_na_hora(self):
        ident = self.perguntar(opcoes=TRES, recomendada="Capa azul")
        tela = self.abrir()
        tela.get_by_role("button", name="Marcar várias").tap()
        tela.get_by_role("button", name="Marcar só uma").tap()
        with tela.expect_response("**/api/responder", timeout=ESPERA_MS):
            self.opcao(tela, "Título curto").tap()
        d = self.crew.decisions()[ident]
        self.assertEqual(
            (d["status"], d["answer"], d["opcao"], d["marcadas"]), ("answered", "Título curto", "Título curto", None)
        )

    def test_a_tela_nao_estoura_com_texto_longo_e_link(self):
        opcoes = [dict(nome="Publicar " + LINK), dict(nome="Esperar mais um pouco antes de publicar tudo isso")]
        self.perguntar(opcoes=opcoes, recomendada=opcoes[0]["nome"], motivo=LINK, saber="texto " * 80)
        for largura in (320, 390):
            with self.subTest(largura=largura):
                tela = self.abrir(largura)
                tela.get_by_role("button", name="Marcar várias").tap()
                for botao in tela.locator(".opcao").all():
                    botao.tap()
                self.caber(tela, largura, ".opcao, .enviar-marcadas, nav button")
                tela.locator(".enviar-marcadas").tap()
                tela.locator("#folha textarea").fill(LINK + " " + "w" * 200)
                self.caber(tela, largura, "#folha, #folha p, #folha textarea, #folha button")
                tela.close()

    def marcar(self, tela, *nomes):
        tela.get_by_role("button", name="Marcar várias").tap()
        for nome in nomes:
            self.opcao(tela, nome).tap()

    def mandar(self, tela, texto=None):
        tela.locator(".enviar-marcadas").tap()
        if texto is not None:
            tela.locator("#folha textarea").fill(texto)
        tela.locator("#folha-enviar").tap()
        tela.get_by_role("button", name="Trocar: Seguimos?").wait_for(timeout=ESPERA_MS)
        tela.wait_for_timeout(500)

    def trocar(self, tela):
        tela.get_by_role("button", name="Trocar: Seguimos?").tap()
        tela.wait_for_timeout(500)

    def caber_do_inicio_a_troca(self, largura, opcoes):
        nomes = [o["nome"] for o in opcoes]
        self.perguntar(opcoes=opcoes, recomendada=nomes[0], trava=LINK, se_errar=LINK)
        tela = self.abrir(largura)
        self.caber(tela, largura, "main h1, .trava, .risco, .opcao, nav button")
        self.marcar(tela, *nomes[:2])
        self.caber(tela, largura, ".opcao, .enviar-marcadas, nav button")
        enviar = tela.locator(".enviar-marcadas").bounding_box()
        for botao in tela.locator(".opcao").all():
            caixa = botao.bounding_box()
            self.assertLessEqual(caixa["y"] + caixa["height"], enviar["y"])
        self.mandar(tela)
        self.caber(tela, largura, "main h1, .opcao, li b")
        self.trocar(tela)
        self.caber(tela, largura, "main h1, .trava, .risco, .opcao, nav button")

    def test_link_comprido_cabe_em_320_em_todas_as_telas(self):
        self.caber_do_inicio_a_troca(320, [dict(nome="Publicar " + LINK), dict(nome="Esperar " + LINK)])

    def test_link_comprido_cabe_em_390_em_todas_as_telas(self):
        self.caber_do_inicio_a_troca(390, [dict(nome="Publicar " + LINK), dict(nome="Esperar " + LINK)])

    def test_palavras_longas_cabem_em_320_em_todas_as_telas(self):
        self.caber_do_inicio_a_troca(320, [dict(nome=n) for n in LONGAS])

    def test_palavras_longas_cabem_em_390_em_todas_as_telas(self):
        self.caber_do_inicio_a_troca(390, [dict(nome=n) for n in LONGAS])

    def test_comparacao_cabe_em_320_em_todas_as_telas(self):
        self.caber_do_inicio_a_troca(320, [dict(nome=n, texto=LINK) for n in LONGAS])

    def test_comparacao_cabe_em_390_em_todas_as_telas(self):
        self.caber_do_inicio_a_troca(390, [dict(nome=n, texto=LINK) for n in LONGAS])

    def test_na_comparacao_de_tres_o_nome_comum_fica_inteiro(self):
        nomes = ("Publicar", "Descartar", "Esperar")
        self.perguntar(opcoes=[dict(nome=n, texto=LINK) for n in nomes], recomendada=nomes[0], visual=None)
        tela = self.abrir(390)
        linhas = tela.evaluate("""() => [...document.querySelectorAll('.opcao .nome')].map((nome) => {
            const trecho = document.createRange();
            trecho.selectNodeContents(nome);
            return trecho.getClientRects().length;
        })""")
        self.assertEqual(linhas, [1, 1, 1])

    def test_a_rede_que_volta_nao_apaga_o_que_ele_esta_marcando(self):
        ident = self.perguntar(opcoes=TRES, recomendada="Capa azul")
        tela = self.abrir()
        tela.context.set_offline(True)
        self.marcar(tela, "Capa azul", "Título curto")
        self.mandar(tela)
        self.trocar(tela)
        self.marcar(tela, "Capa azul")
        with tela.expect_response("**/api/responder", timeout=ESPERA_MS):
            tela.context.set_offline(False)
        for _ in range(2):
            with tela.expect_response("**/api/lista", timeout=ESPERA_MS):
                pass
        self.opcao(tela, "Nada disso").tap()
        self.mandar(tela)
        self.assertEqual(self.crew.decisions()[ident]["marcadas"], ["Título curto", "Nada disso"])

    def test_marcando_nao_ha_escrever_que_perca_as_marcas(self):
        self.perguntar(opcoes=TRES, recomendada="Capa azul")
        tela = self.abrir()
        escrever = tela.get_by_role("button", name="Escrever")
        self.assertTrue(escrever.is_visible())
        self.marcar(tela, "Capa azul", "Título curto")
        self.assertFalse(escrever.is_visible())
        tela.get_by_role("button", name="Marcar só uma").tap()
        self.assertTrue(escrever.is_visible())

    def test_trocar_a_combinacao_mantem_a_observacao_e_desfazer_tira_as_marcas(self):
        ident = self.perguntar(opcoes=TRES, recomendada="Capa azul")
        tela = self.abrir()
        self.marcar(tela, "Capa azul", "Título curto")
        self.mandar(tela, "sem pressa")
        self.trocar(tela)
        self.marcar(tela, "Nada disso")
        self.mandar(tela)
        d = self.crew.decisions()[ident]
        self.assertEqual(d["marcadas"], [o["nome"] for o in TRES])
        self.assertTrue(d["answer"].endswith("» e «Nada disso». O dono acrescentou: sem pressa"), d["answer"])
        self.trocar(tela)
        tela.get_by_role("button", name="Desfazer").tap()
        tela.get_by_role("button", name="Não sei").wait_for(timeout=ESPERA_MS)
        self.marcar(tela)
        self.assertEqual(tela.locator('.opcao[aria-pressed="true"]').count(), 0)

    def test_trocar_sem_observacao_abre_a_folha_vazia(self):
        self.perguntar(opcoes=TRES, recomendada="Capa azul")
        tela = self.abrir()
        self.marcar(tela, "Capa azul", "Título curto")
        self.mandar(tela)
        self.trocar(tela)
        self.marcar(tela)
        tela.locator(".enviar-marcadas").tap()
        self.assertEqual(tela.locator("#folha textarea").input_value(), "")

    def test_enter_abre_o_envio_das_marcadas(self):
        self.perguntar(opcoes=TRES, recomendada="Capa azul")
        tela = self.abrir()
        self.marcar(tela)
        tela.evaluate("document.activeElement.blur()")
        for tecla in ("1", "2", "Enter"):
            tela.keyboard.press(tecla)
        self.assertIn("Marcadas: Capa azul + Título curto", tela.locator("#folha").inner_text())

    def test_a_opcao_com_o_nome_da_soma_ainda_se_escolhe(self):
        soma = "Capa azul + Título curto"
        ident = self.perguntar(opcoes=[*TRES[:2], dict(nome=soma)], recomendada="Capa azul")
        tela = self.abrir()
        self.marcar(tela, "Capa azul", "Título curto")
        self.mandar(tela)
        self.trocar(tela)
        self.opcao(tela, soma).tap()
        tela.get_by_role("button", name="Trocar: Seguimos?").wait_for(timeout=ESPERA_MS)
        self.assertEqual(self.crew.decisions()[ident]["opcao"], soma)
        tela.wait_for_timeout(500)
        self.trocar(tela)
        self.marcar(tela)
        self.assertEqual(tela.locator('.opcao[aria-pressed="true"]').count(), 0)

    def caber(self, tela, largura, seletor):
        self.assertLessEqual(tela.evaluate("document.documentElement.scrollWidth"), largura)
        fora = tela.evaluate(
            """([seletor, largura]) => [...document.querySelectorAll(seletor)].filter((e) => {
                const c = e.getBoundingClientRect();
                return c.width && (c.left < 0 || c.right > largura || e.scrollWidth > e.clientWidth + 1);
            }).map((e) => e.textContent.slice(0, 40))""",
            [seletor, largura],
        )
        self.assertEqual(fora, [])


if __name__ == "__main__":
    unittest.main()
