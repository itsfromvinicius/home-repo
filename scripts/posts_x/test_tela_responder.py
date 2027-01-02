import json
import struct
import zlib
from urllib.parse import parse_qs, urlsplit

from scripts.posts_x import responder
from scripts.posts_x.test_responder import COISA, ComRascunhos
from scripts.posts_x.test_tela_pagina import Tela

LONGO = "Uma frase comprida sobre agentes que rodam a noite inteira. " * 4


def liso(cor, largura=160, altura=90):
    def pedaco(nome, dados):
        return struct.pack(">I", len(dados)) + nome + dados + struct.pack(">I", zlib.crc32(nome + dados))

    linhas = (b"\0" + bytes.fromhex(cor) * largura) * altura
    cabeca = struct.pack(">IIBBBBB", largura, altura, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n" + pedaco(b"IHDR", cabeca) + pedaco(b"IDAT", zlib.compress(linhas)) + pedaco(b"IEND", b"")
    )


class Responder(Tela):
    item, escrever, anotado = ComRascunhos.item, ComRascunhos.escrever, ComRascunhos.anotado

    def setUp(self):
        if self._testMethodName == "test_outras_ideias_e_sem_alvo_tem_fundo_proprio":
            self.APARELHO = {**self.APARELHO, "service_workers": "block"}
        super().setUp()
        self.escrever(
            self.item("2006000000000000001", 1, texto=COISA),
            self.item("2006000000000000002", 5, texto=LONGO, autor="exemplo_bia"),
        )

    def abrir_popup(self, seletor):
        link = self.pagina.locator(seletor)
        original = urlsplit(link.get_attribute("href"))
        self.assertEqual((original.scheme, original.netloc), ("https", "x.com"))
        local = f"http://127.0.0.1:{self.servidor.server_port}/app/icone.png"
        link.evaluate("(a, url) => { a.href = url; }", local)
        with self.pagina.expect_popup() as aberta:
            link.click()
        popup = aberta.value
        popup.wait_for_load_state()
        self.assertEqual(popup.url, local)
        self.assertTrue(popup.locator("img").evaluate("img => img.naturalWidth > 0"))
        popup.close()

    def entrar(self):
        self.abrir()
        self.ve(".abas b", "2")
        self.foto("responder-0-aba")
        self.pagina.click('.abas a[href="responder.html"]')
        self.pagina.wait_for_selector("article")

    def fundo(self, seletor):
        return self.pagina.evaluate("s => getComputedStyle(document.querySelector(s)).backgroundColor", seletor)

    def test_outras_ideias_e_sem_alvo_tem_fundo_proprio(self):
        self.abrir()
        ideia = {"id": "1", "texto": "Uma ideia.", "assunto": "", "contexto": "", "tem_rascunho": False}
        sessao = {"dia": "d", "rodada": 1, "total": 1, "pendentes": [ideia], "voltas": [], "mais": False}
        self.contexto.route("**/ideias", lambda rota: rota.fulfill(json=sessao))
        self.pagina.click("#outras")
        self.pagina.wait_for_selector(".ideia-decisoes")
        self.foto("outras-ideias")
        self.assertEqual(self.fundo("#ideias"), "rgb(255, 255, 255)")
        self.assertEqual(self.fundo("#ideias header"), "rgb(255, 255, 255)")
        self.assertEqual(self.fundo(".ideia-decisoes button:last-child"), "rgb(18, 16, 12)")
        pendente = {"pedido": "p", "versao": 1, "tipo": "reply", "truncado": False, "texto": "Um pedido."}
        lido = {"itens": [], "falha": False, "pendentes": [pendente]}
        self.contexto.route("**/responder.json", lambda rota: rota.fulfill(json=lido))
        self.pagina.goto(f"http://127.0.0.1:{self.servidor.server_port}/app/responder.html")
        self.pagina.wait_for_selector("#sem-alvo")
        self.assertEqual(self.fundo("#sem-alvo"), "rgb(221, 241, 232)")

    def avisar(self, quando):
        arquivo = self.pasta.parent / responder.PASTA / "aviso.json"
        arquivo.write_text(
            json.dumps({"quando": quando, "ids": ["2006000000000000001", "2006000000000000002"]}), encoding="utf-8"
        )

    def test_um_aviso_agrupado_que_some_depois_de_visto_e_volta_com_outro(self):
        self.avisar("2026-12-27T11:00:00+00:00")
        self.abrir()
        self.ve(".faixa.novos", "2 posts novos para responder.")
        self.assertEqual(self.pagina.locator(".faixa.novos").count(), 1)
        self.assertEqual(self.pagina.evaluate("document.documentElement.scrollWidth - innerWidth"), 0)
        self.foto("responder-0-aviso")
        self.pagina.click(".faixa.novos a")
        self.pagina.wait_for_selector("article")
        self.abrir()
        self.assertEqual(self.pagina.locator(".faixa.novos").count(), 0)
        self.avisar("2026-12-27T12:00:00+00:00")
        self.abrir()
        self.ve(".faixa.novos", "2 posts novos")

    def test_o_post_aparece_como_no_x_com_imagem_da_casa(self):
        pasta = self.pasta.parent / responder.PASTA / "img"
        pasta.mkdir()
        for numero, cor in enumerate(("00754e", "1d6fe0", "b3261e")):
            (pasta / f"{numero:012x}.png").write_bytes(liso(cor))
        rosto, um, dois = (f"{numero:012x}.png" for numero in range(3))
        outro = {
            "nome": "Bia Exemplo",
            "autor": "exemplo_bia",
            "foto": rosto,
            "texto": "O post citado.\nSegunda linha.",
        }
        acima = {"nome": "Caio Exemplo", "autor": "exemplo_caio", "texto": "O post de cima."}
        mais = {
            "nome": "Ana Exemplo",
            "foto": rosto,
            "imagens": [um, dois],
            "citado": outro | {"video": um},
            "acima": acima,
            "resposta_a": "exemplo_caio",
        }
        self.escrever(self.item("2006000000000000001", 1, texto="Primeira linha.\n\nOutra linha.", **mais))
        self.abrir()
        self.pagina.click('.abas a[href="responder.html"]')
        self.pagina.wait_for_function(
            "[...document.querySelectorAll('article img')].length === 5 && [...document.querySelectorAll('article img')].every(i => i.complete && i.naturalWidth)"
        )
        self.assertEqual(self.pagina.inner_text(".dele"), "Primeira linha.\n\nOutra linha.")
        self.assertIn("Ana Exemplo @exemplo_ana", self.pagina.inner_text(".ler > .quem"))
        self.assertIn("O post de cima.", self.pagina.inner_text(".acima"))
        self.assertIn("Segunda linha.", self.pagina.inner_text(".citado"))
        self.assertEqual(self.pagina.evaluate("document.documentElement.scrollWidth - innerWidth"), 0)
        self.foto("responder-4-como-no-x")

    def test_a_tela_de_posts_com_index_antigo_nao_para(self):
        erros = []
        self.pagina.on("pageerror", lambda erro: erros.append(str(erro)))
        self.pagina.add_init_script(
            "new MutationObserver(() => document.querySelector('.abas')?.remove()).observe(document, {childList: true, subtree: true})"
        )
        self.abrir()
        self.assertEqual((self.pagina.locator(".abas").count(), erros), (0, []))
        self.assertGreater(self.pagina.locator("#app .mesa, #app .faixa, #app p").count(), 0)

    def ver_tipo(self, numero, tipo):
        self.pagina.click(f'article[data-id="{numero}"] [data-ver="{tipo}"]')

    def destino(self, numero, tipo):
        href = self.pagina.get_attribute(f'article[data-id="{numero}"] [data-tipo="{tipo}"] a', "href")
        return urlsplit(href).path, {chave: valor[0] for chave, valor in parse_qs(urlsplit(href).query).items()}

    def artigos(self, quantos):
        self.pagina.wait_for_function("n => document.querySelectorAll('article').length === n", arg=quantos)

    def test_cabe_no_celular_e_texto_de_terceiro_nao_vira_html(self):
        self.entrar()
        self.assertEqual(self.pagina.inner_text("article:first-of-type .dele"), COISA)
        self.assertEqual(
            self.pagina.evaluate("[window.furo, document.querySelectorAll('article img').length]"), [None, 0]
        )
        self.assertEqual(self.pagina.locator("article:first-of-type .tipo").all_inner_texts(), ["Reply", "Quote"])
        ordem = "[...document.querySelector('article').querySelectorAll('.arroba, .dele, .ver, .tipo, textarea')].map(e => e.className || e.tagName)"
        self.assertEqual(self.pagina.evaluate(ordem), ["arroba", "dele", "ver", "tipo", "tipo", "TEXTAREA", "TEXTAREA"])
        self.assertIn("há 1 h", self.pagina.inner_text("article:first-of-type .quem"))
        self.assertEqual(self.pagina.evaluate("document.documentElement.scrollWidth - innerWidth"), 0)
        baixos = "[...document.querySelectorAll('a, button')].filter(b => b.getClientRects().length && b.getBoundingClientRect().height < 44).map(b => b.textContent)"
        self.assertEqual(self.pagina.evaluate(baixos), [])
        self.foto("responder-1-lista")

    def test_o_texto_editado_vai_no_endereco_e_fica_ate_o_postei(self):
        self.entrar()
        numero = "2006000000000000001"
        self.pagina.fill(f'article[data-id="{numero}"] [data-tipo="reply"] textarea', "Mudei & pronto?")
        self.assertEqual(
            self.destino(numero, "reply"), ("/intent/post", {"in_reply_to": numero, "text": "Mudei & pronto?"})
        )
        quote = f'article[data-id="{numero}"] [data-tipo="quote"]'
        self.contexto.grant_permissions(["clipboard-read"])
        self.ver_tipo(numero, "quote")
        self.pagina.fill(f"{quote} textarea", "Citação editada & pronta")
        self.assertEqual(self.pagina.locator(f"{quote} a").count(), 0)
        self.pagina.click(f"{quote} .copiar")
        self.pagina.wait_for_selector(f"{quote} a")
        self.assertEqual(self.pagina.evaluate("navigator.clipboard.readText()"), "Citação editada & pronta")
        self.assertEqual(self.pagina.get_attribute(f"{quote} a", "href"), f"https://x.com/exemplo_ana/status/{numero}")
        self.assertIn("Repostar > Citar e cole", self.pagina.inner_text(f"{quote} .como"))
        self.abrir_popup(f"{quote} a")
        self.pagina.wait_for_selector(f"{quote} .aberto")
        caixa = f'article[data-id="{numero}"] [data-tipo="reply"]'
        self.ver_tipo(numero, "reply")
        self.abrir_popup(f"{caixa} a")
        self.pagina.wait_for_selector(f"{caixa} .aberto")
        self.pagina.reload()
        self.pagina.wait_for_selector(f"{caixa} .aberto")
        self.assertEqual(self.pagina.input_value(f"{caixa} textarea"), "Mudei & pronto?")
        citacao, resposta = self.anotado()
        self.assertEqual((citacao["texto"], resposta["texto"]), ("Citação editada & pronta", "Mudei & pronto?"))
        self.foto("responder-2-aberto-no-x")
        self.pagina.click(f'{caixa} [data-a="postei"]')
        self.pagina.wait_for_selector(caixa, state="detached")
        linhas = self.anotado()
        self.assertEqual(linhas[:-1], [citacao, resposta])
        self.assertEqual(
            [(linha["o_que"], linha["id"], linha["tipo"]) for linha in linhas[:-1]],
            [("usei", numero, "quote"), ("usei", numero, "reply")],
        )
        textos = {(linha["id"], linha["tipo"]): linha["texto"] for linha in linhas[:-1]}
        fim = linhas[-1]
        chave = fim["id"], fim["tipo"]
        texto = fim.get("texto", textos.get(chave))
        self.assertEqual((fim["o_que"], *chave, texto), ("postei", numero, "reply", "Mudei & pronto?"))

    def test_postei_tira_o_post_e_desfazer_traz_de_volta(self):
        self.entrar()
        caixa = 'article[data-id="2006000000000000001"] [data-tipo="reply"]'
        self.abrir_popup(f"{caixa} .abrir")
        self.pagina.click(f'{caixa} [data-a="postei"]')
        self.artigos(1)
        self.pagina.click('#aviso [data-a="desfazer"]')
        self.artigos(2)
        self.pagina.wait_for_selector(f"{caixa} .aberto")
        self.assertEqual([linha["o_que"] for linha in self.anotado()], ["usei", "postei", "desfazer"])

    def test_so_o_ultimo_texto_copiado_fica_confirmado(self):
        self.entrar()
        self.contexto.grant_permissions(["clipboard-read"])
        a = 'article[data-id="2006000000000000001"] [data-tipo="quote"]'
        b = 'article[data-id="2006000000000000002"] [data-tipo="quote"]'
        for numero in ("2006000000000000001", "2006000000000000002"):
            self.ver_tipo(numero, "quote")
        self.pagina.fill(f"{a} textarea", "Texto A")
        self.pagina.fill(f"{b} textarea", "Texto B")
        for atual, outro, texto in ((a, b, "Texto A"), (b, a, "Texto B"), (a, b, "Texto A")):
            self.pagina.click(f"{atual} .copiar")
            self.pagina.wait_for_selector(f"{atual} a")
            self.assertEqual(self.pagina.locator(f"{outro} a").count(), 0)
            self.assertEqual(self.pagina.evaluate("navigator.clipboard.readText()"), texto)
        negada = "{writeText: () => Promise.reject(new Error('negada'))}"
        self.pagina.evaluate(f"Object.defineProperty(navigator, 'clipboard', {{value: {negada}}})")
        self.pagina.click(f"{b} .copiar")
        self.pagina.wait_for_selector(f"{b} .falhou")
        self.assertEqual(self.pagina.locator(f"{a} a").count(), 0)

    def falhar_copia(self, clipboard):
        self.entrar()
        self.pagina.evaluate(f"Object.defineProperty(navigator, 'clipboard', {{value: {clipboard}}})")
        abertas = []
        self.contexto.on("page", lambda pagina: abertas.append(pagina))
        quote = 'article[data-id="2006000000000000001"] [data-tipo="quote"]'
        self.ver_tipo("2006000000000000001", "quote")
        self.pagina.click(f"{quote} .copiar")
        self.pagina.wait_for_selector(f"{quote} .falhou")
        selecao = "e => e.value.slice(e.selectionStart, e.selectionEnd)"
        self.assertEqual(self.pagina.eval_on_selector(f"{quote} textarea", selecao), "Saber onde parou é o difícil.")
        self.pagina.wait_for_timeout(7500)
        self.assertTrue(self.pagina.is_visible(f"{quote} .falhou"))
        self.assertEqual(abertas, [])
        self.assertEqual(list(self.pasta.parent.rglob("retorno.jsonl")), [])
        self.foto("responder-7-nao-copiou")
        self.abrir_popup(f"{quote} a")
        self.pagina.wait_for_selector(f"{quote} .aberto")
        self.assertEqual([linha["o_que"] for linha in self.anotado()], ["usei"])

    def test_sem_area_de_transferencia_nao_abre_nem_anota_sozinho(self):
        self.falhar_copia("undefined")

    def test_copia_negada_depois_do_toque_nao_abre_nem_anota_sozinho(self):
        negada = "{writeText: () => new Promise((_, nao) => setTimeout(() => nao(new Error('negada')), 300))}"
        self.falhar_copia(negada)

    def test_nao_serve_tira_da_lista_e_ate_esvaziar(self):
        self.entrar()
        self.pagina.click("article:first-of-type .nao")
        self.artigos(1)
        self.pagina.click("article:first-of-type .nao")
        self.ve(".nada", "Nada para responder")
        self.assertEqual([linha["o_que"] for linha in self.anotado()], ["nao_serve", "nao_serve"])
        self.foto("responder-3-vazia")
