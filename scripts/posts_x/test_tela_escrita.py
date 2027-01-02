import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.posts_x import casca, escrita, responder, revisar, test_escrita, test_responder, test_tela_pagina


class SemRede(unittest.TestCase):
    def test_os_dois_pontos_de_entrada_e_a_comparacao_vem_na_casca(self):
        raiz = Path(__file__).parent
        with tempfile.TemporaryDirectory() as pasta:
            cache = casca.ler(Path(pasta), raiz / "telas/sw.js").decode()
        for modulo in ("telas/post.mjs", "telas/responder.mjs", "telas/escrita.mjs"):
            arquivo = raiz / modulo
            self.assertIn("data-escrita", arquivo.read_text(encoding="utf-8"))
            self.assertIn(f'"{arquivo.name}"', cache)
        self.assertIn('"escrita.css"', cache)
        for pagina in ("index.html", "responder.html"):
            texto = (raiz / "telas" / pagina).read_text(encoding="utf-8")
            self.assertIn('src="escrita.mjs"', texto)
            self.assertIn('href="escrita.css"', texto)


class Comparar(test_tela_pagina.Tela):
    item = test_responder.ComRascunhos.item
    escrever = test_responder.ComRascunhos.escrever

    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(escrita, "avaliar", side_effect=test_escrita.contrato))

    def conferir_origem(self, numero):
        self.ve("#escrita .pedido-escrita b", f"versão {numero}")

    def mostrar_notas(self):
        resumo = self.pagina.locator("#escrita .notas-escrita > summary")
        resumo.wait_for()
        if not self.pagina.locator("#escrita .notas-escrita[open]").count():
            resumo.tap()

    def guardar(self, seletor, nota):
        self.mostrar_notas()
        self.pagina.select_option("#escrita " + seletor, nota)
        self.ve("#escrita [role=status]", "Guardado.")
        self.assertEqual(self.pagina.input_value("#escrita " + seletor), nota)

    def test_mostra_o_pedido_e_as_mudancas_no_pc_e_no_celular(self):
        dados = revisar.ler(self.pasta)
        post = dados["posts"][0]
        self.abrir()
        self.ve(".mesa .ver-escrita", "Ver a escrita")
        self.pagina.tap(".mesa .ver-escrita")
        self.ve("#escrita h2", "Texto atual")
        self.assertEqual(self.pagina.locator("#escrita [name=versao]").count(), 0)
        self.pagina.tap("#escrita header button")
        post["versoes"] += [
            {"n": n, "texto": f"O farol {n} <img>.", "imagem": "", "checado": True} for n in range(2, 7)
        ]
        post["comentarios"] = [
            {"versao": 3, "comentario": "Mostre a luz", "alvo": "geral", "quando": "2026-01-03T11:00:00Z"}
        ]
        revisar.gravar(self.pasta, dados)
        for largura in (1440, 390):
            self.pagina.set_viewport_size({"width": largura, "height": 844})
            self.pagina.reload()
            self.pagina.tap('.mesa .ver-escrita[data-versao="6"]')
            self.conferir_origem(3)
            self.ve("#escrita del", "5")
            self.ve("#escrita ins", "6")
            self.assertFalse(self.pagina.locator("#escrita img").count())
            self.assertTrue(self.pagina.locator("#escrita").evaluate("d=>d.clientWidth===d.scrollWidth"))
            self.foto(f"escrita-antes-depois-{largura}")
            self.pagina.tap("#escrita [data-origem]")
            self.ve("#escrita del", "3")
            self.pagina.tap("#escrita header button")
        self.assertEqual(revisar.ler(self.pasta), dados)

    def test_comparar_e_voltar_nao_mexe_no_post(self):
        dados = revisar.ler(self.pasta)
        post = dados["posts"][0]
        post["versoes"].append(post["versoes"][0] | {"n": 2, "texto": "The old lamp.\n\nRead the label."})
        post["comentarios"] = [
            {"versao": 1, "comentario": "Compare as lâmpadas", "alvo": "geral", "quando": "2026-01-03T11:00:00Z"}
        ]
        revisar.gravar(self.pasta, dados)
        self.abrir()
        self.pagina.tap(".mesa .ver-escrita")
        self.ve("#escrita", "Compare as lâmpadas")
        self.assertFalse(self.pagina.locator("#escrita [data-peca]").first.is_visible())
        self.guardar('[data-peca="gancho"][data-versao="1"]', "5")
        self.guardar('[data-peca="gancho"][data-versao="2"]', "0")
        self.ve("#escrita", "Sua nota: piorou")
        self.guardar("[name=atendida]", "nao")
        self.pagina.click("#escrita button")
        self.pagina.wait_for_selector("#escrita", state="detached")
        self.assertEqual(revisar.ler(self.pasta), dados)
        post["versoes"].append(post["versoes"][-1] | {"n": 3, "texto": "A new lamp."})
        revisar.gravar(self.pasta, dados)
        self.pagina.reload()
        self.pagina.tap('.mesa .ver-escrita[data-versao="3"]')
        self.conferir_origem(1)
        self.conferir("3", "")
        self.conferir("2", "0")

    def conferir(self, versao, valor):
        self.mostrar_notas()
        seletor = f'#escrita [data-versao="{versao}"][data-peca="gancho"]'
        self.assertEqual(self.pagina.input_value(seletor), valor)

    def test_comparar_resposta_editada_preserva_as_duas_opcoes(self):
        self.escrever(self.item("1", 1))
        self.pagina.goto(f"http://127.0.0.1:{self.servidor.server_port}/app/responder.html")
        for tipo in ("reply", "quote"):
            rascunho = self.pagina.locator(f'[data-tipo="{tipo}"]')
            original = rascunho.locator("textarea").input_value()
            self.pagina.tap(f'[data-ver="{tipo}"]')
            rascunho.locator(".ver-escrita").tap()
            self.guardar(f'[data-versao="{tipo}"][data-peca="gancho"]', "0")
            self.pagina.click("#escrita button")
            texto = test_responder.COISA + tipo
            rascunho.locator("textarea").fill(texto)
            rascunho.locator(".ver-escrita").tap()
            self.ve("#escrita", "Antes de editar")
            self.ve("#escrita", texto)
            self.assertEqual(self.pagina.locator("#escrita img").count(), 0)
            self.conferir(tipo, "0")
            self.conferir(tipo + "-editada", "")
            self.guardar(f'[data-versao="{tipo}-editada"][data-peca="gancho"]', "4")
            self.pagina.click("#escrita button")
            self.assertEqual(rascunho.locator("textarea").input_value(), texto)
            rascunho.locator(".ver-escrita").tap()
            self.conferir(tipo + "-editada", "4")
            self.conferir(tipo, "0")
            self.pagina.click("#escrita button")
            rascunho.locator("textarea").fill(original)
            rascunho.locator(".ver-escrita").tap()
            self.conferir(tipo, "0")
            self.pagina.click("#escrita button")
        self.assertFalse((self.pasta.parent / responder.PASTA / "retorno.jsonl").exists())
