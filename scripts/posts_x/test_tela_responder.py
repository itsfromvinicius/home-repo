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
        super().setUp()
        self.escrever(
            self.item("2006000000000000001", 1, texto=COISA),
            self.item("2006000000000000002", 5, texto=LONGO, autor="exemplo_bia"),
        )
        self.contexto.route(
            "https://x.com/**", lambda rota: rota.fulfill(body="x de mentira", content_type="text/html")
        )

    def entrar(self):
        self.abrir()
        self.ve(".abas b", "2")
        self.foto("responder-0-aba")
        self.pagina.click('.abas a[href="responder.html"]')
        self.pagina.wait_for_selector("article")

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
        self.assertIn("Ana Exemplo @exemplo_ana", self.pagina.inner_text("article > .quem"))
        self.assertIn("O post de cima.", self.pagina.inner_text(".acima"))
        self.assertIn("Segunda linha.", self.pagina.inner_text(".citado"))
        self.assertEqual(self.pagina.evaluate("document.documentElement.scrollWidth - innerWidth"), 0)
        self.foto("responder-4-como-no-x")

    def test_tipo_artigo_midia_vista_e_texto_longo_sem_corte(self):
        artigo = {"titulo": "Um artigo inventado", "resumo": LONGO}
        self.escrever(
            self.item(
                "2006000000000000001",
                1,
                texto=LONGO * 3,
                reply=LONGO,
                tipo="artigo",
                artigo=artigo,
                visto="vídeo: não vi",
            )
        )
        self.abrir()
        self.pagina.click('.abas a[href="responder.html"]')
        self.pagina.wait_for_selector("article")
        self.assertEqual(self.pagina.text_content(".especie"), "Artigo")
        self.assertEqual(self.pagina.inner_text(".artigo b"), "Um artigo inventado")
        self.assertEqual(self.pagina.inner_text(".vista"), "Modelo · vídeo: não vi")
        cortados = "[...document.querySelectorAll('textarea, .dele, .artigo .texto')].filter(e => e.scrollHeight > e.clientHeight + 1).length"
        self.assertEqual(self.pagina.evaluate(cortados), 0)
        self.assertEqual(self.pagina.evaluate("document.documentElement.scrollWidth - innerWidth"), 0)
        self.foto("responder-5-artigo-e-texto-longo")

    def test_muitas_entradas_o_mais_novo_primeiro_e_as_de_mais_de_3_horas_embaixo(self):
        horas = [(numero % 8) + (0.5 if numero % 2 else 0.25) for numero in range(60)]
        self.escrever(
            *[self.item(str(3000 + numero), atras, autor=f"exemplo_{numero}") for numero, atras in enumerate(horas)]
        )
        self.abrir()
        self.pagina.click('.abas a[href="responder.html"]')
        self.artigos(60)
        idades = self.pagina.evaluate("[...document.querySelectorAll('article')].map(a => Number(a.dataset.id) - 3000)")
        ordem = [horas[numero] for numero in idades]
        self.assertEqual(ordem, sorted(horas))
        antigos = self.pagina.evaluate("document.querySelectorAll('.antigos ~ article').length")
        self.assertEqual(antigos, sum(atras > 3 for atras in horas))
        self.assertIn("há 15 min", self.pagina.inner_text("article:first-of-type .quem"))
        self.assertIn("sininho", self.pagina.inner_text(".fonte"))
        self.assertEqual(self.pagina.evaluate("document.documentElement.scrollWidth - innerWidth"), 0)
        self.pagina.click("article:first-of-type .nao")
        self.artigos(59)
        self.foto("responder-6-muitas")

    def test_postei_tira_o_post_e_desfazer_traz_de_volta(self):
        self.entrar()
        caixa = 'article[data-id="2006000000000000001"] [data-tipo="reply"]'
        with self.pagina.expect_popup() as aberta:
            self.pagina.click(f"{caixa} .abrir")
        aberta.value.close()
        self.pagina.click(f'{caixa} [data-a="postei"]')
        self.artigos(1)
        self.pagina.click('#aviso [data-a="desfazer"]')
        self.artigos(2)
        self.pagina.wait_for_selector(f"{caixa} .aberto")
        self.assertEqual([linha["o_que"] for linha in self.anotado()], ["usei", "postei", "desfazer"])

    def test_a_tela_de_posts_com_index_antigo_nao_para(self):
        erros = []
        self.pagina.on("pageerror", lambda erro: erros.append(str(erro)))
        self.pagina.add_init_script(
            "new MutationObserver(() => document.querySelector('.abas')?.remove()).observe(document, {childList: true, subtree: true})"
        )
        self.abrir()
        self.assertEqual((self.pagina.locator(".abas").count(), erros), (0, []))
        self.assertGreater(self.pagina.locator("#app .mesa, #app .faixa, #app p").count(), 0)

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
        self.assertEqual(self.pagina.locator("article:first-of-type .selo").all_inner_texts(), ["REPLY", "QUOTE"])
        ordem = "[...document.querySelector('article').querySelectorAll('.arroba, .dele, .ver, .selo, textarea')].map(e => e.className || e.tagName)"
        self.assertEqual(self.pagina.evaluate(ordem), ["arroba", "dele", "ver", "selo", "TEXTAREA", "selo", "TEXTAREA"])
        self.assertIn("há 1 h", self.pagina.inner_text("article:first-of-type .quem"))
        self.assertEqual(self.pagina.evaluate("document.documentElement.scrollWidth - innerWidth"), 0)
        baixos = "[...document.querySelectorAll('a, button')].filter(b => b.getBoundingClientRect().height < 44).map(b => b.textContent)"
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
        self.assertEqual(self.pagina.get_attribute(f"{quote} a", "href"), f"https://x.com/exemplo_ana/status/{numero}")
        self.assertIn("Repostar > Citar e cole", self.pagina.inner_text(f"{quote} .como"))
        self.contexto.grant_permissions(["clipboard-read"])
        self.pagina.fill(f"{quote} textarea", "Citação editada & pronta")
        with self.pagina.expect_popup() as citada:
            self.pagina.click(f"{quote} a")
        citada.value.close()
        self.assertEqual(self.pagina.evaluate("navigator.clipboard.readText()"), "Citação editada & pronta")
        self.pagina.wait_for_selector(f"{quote} .aberto")
        with self.pagina.expect_popup() as aberta:
            self.pagina.click(f'article[data-id="{numero}"] [data-tipo="reply"] a')
        aberta.value.close()
        caixa = f'article[data-id="{numero}"] [data-tipo="reply"]'
        self.pagina.wait_for_selector(f"{caixa} .aberto")
        self.pagina.reload()
        self.pagina.wait_for_selector(f"{caixa} .aberto")
        self.assertEqual(self.pagina.input_value(f"{caixa} textarea"), "Mudei & pronto?")
        _, linha = self.anotado()
        self.assertEqual((linha["o_que"], linha["tipo"], linha["texto"]), ("usei", "reply", "Mudei & pronto?"))
        self.foto("responder-2-aberto-no-x")
        self.pagina.click(f'{caixa} [data-a="postei"]')
        self.pagina.wait_for_selector(caixa, state="detached")
        self.assertEqual([linha["o_que"] for linha in self.anotado()], ["usei", "usei", "postei"])

    def test_nao_serve_tira_da_lista_e_ate_esvaziar(self):
        self.entrar()
        self.pagina.click("article:first-of-type .nao")
        self.artigos(1)
        self.pagina.click("article:first-of-type .nao")
        self.ve(".nada", "Nada para responder")
        self.assertEqual([linha["o_que"] for linha in self.anotado()], ["nao_serve", "nao_serve"])
        self.foto("responder-3-vazia")
