import json

from scripts.posts_x import responder
from scripts.posts_x.test_responder import ComRascunhos
from scripts.posts_x.test_tela_pagina import Tela

MEU = {"nome": "Eu Exemplo", "autor": "exemplo_eu", "texto": "Meu post sobre agentes que rodam à noite."}
NOVO, DELE, VELHO = ('article[data-id="200600000000000000%d"]' % n for n in (1, 2, 3))


class Responderam(Tela):
    item, escrever, anotado = ComRascunhos.item, ComRascunhos.escrever, ComRascunhos.anotado

    def setUp(self):
        super().setUp()
        self.escrever(
            self.item("2006000000000000001", 0.5),
            self.item("2006000000000000002", 2, respondeu_a_voce=True, acima=MEU, resposta_a="exemplo_eu"),
            self.item("2006000000000000003", 5, respondeu_a_voce=True, quote=""),
        )
        (self.pasta.parent / responder.PASTA / responder.LIGADO).touch()

    def entrar(self):
        self.abrir()
        self.pagina.click('.abas a[href="responder.html"]')
        self.pagina.wait_for_selector("article")

    def cabe(self):
        self.assertEqual(self.pagina.evaluate("document.documentElement.scrollWidth - innerWidth"), 0)

    def decidir(self, caixa, acao, nota=""):
        self.pagina.click(f"{caixa} .mais")
        self.pagina.fill(f"{caixa} textarea.nota", nota)
        self.pagina.click(f'{caixa} [data-a="{acao}"]')

    def test_quem_respondeu_vem_primeiro_e_as_decisoes_cabem_no_celular(self):
        self.entrar()
        ids = self.pagina.eval_on_selector_all("article", "as => as.map(a => a.dataset.id.slice(-1))")
        self.assertEqual(ids, ["2", "3", "1"])
        self.ve(DELE, "Respondeu a você")
        self.ve(f"{DELE} .seu", "Seu post")
        self.assertEqual(self.pagina.locator(f"{VELHO} .seu").count(), 0)
        self.assertEqual(self.pagina.locator(f"{NOVO} p.selo").count(), 0)
        self.cabe()
        self.foto("responderam-1-topo")
        reply = f'{DELE} [data-tipo="reply"]'
        self.decidir(reply, "nota", "mais curto")
        self.ve(reply, "mais curto")
        self.decidir(reply, "devolvida", "sem pergunta")
        self.ve(reply, "Ainda não veio outro rascunho")
        self.assertEqual(self.pagina.locator(f'{DELE} [data-tipo="quote"] textarea').count(), 1)
        self.cabe()
        self.pagina.locator(reply).scroll_into_view_if_needed()
        self.foto("responderam-2-refazer")
        self.falhar()
        self.entrar()
        self.ve(reply, "A tentativa não trouxe texto")
        self.ve(reply, "Tentar de novo")
        velho = f'{VELHO} [data-tipo="reply"]'
        self.pagina.click(f"{velho} .mais")
        self.ve(velho, "até 3 h")
        self.assertEqual(self.pagina.locator(f'{velho} [data-a="devolvida"]').count(), 0)
        self.cabe()
        self.pagina.locator(velho).scroll_into_view_if_needed()
        self.foto("responderam-3-mais-de-3h")
        self.pagina.click(f'{velho} [data-a="recusada"]')
        self.pagina.wait_for_function("s => !document.querySelector(s)", arg=velho)
        self.assertEqual(list(self.pasta.parent.rglob("retorno.jsonl")), [])
        self.foto("responderam-4-recusado")

    def falhar(self):
        [pedido] = responder.pendentes(self.pasta)
        linha = {campo: pedido[campo] for campo in ("id", "tipo", "versao", "quando")}
        arquivo = self.pasta.parent / responder.PASTA / responder.ANDAMENTO
        arquivo.write_text(json.dumps({"pedidos": [linha | {"estado": "falhou", "motivo": "vazia"}]}))
