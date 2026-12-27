from scripts.posts_x import responder
from scripts.posts_x.test_responder import ComRascunhos


class Responderam(ComRascunhos):
    def itens(self):
        return responder.dados(self.pasta)["itens"]

    def test_quem_respondeu_a_ele_vem_primeiro_mesmo_mais_velho(self):
        meu = {"nome": "Eu", "autor": "eu", "texto": "Meu post."}
        self.escrever(
            self.item("1", 1),
            self.item("2", 5, respondeu_a_voce=True, acima=meu),
            self.item("3", 2, respondeu_a_voce=True),
            self.item("4", 0.5, respondeu_a_voce="sim"),
        )
        self.assertEqual(self.ids(), ["3", "2", "4", "1"])
        sem, com = self.itens()[:2]
        self.assertEqual((sem["acima"], com["acima"]["texto"]), (None, "Meu post."))
        self.assertEqual([item["respondeu_a_voce"] for item in self.itens()], [True, True, False, False])

    def test_o_leitor_sabe_o_que_ja_foi_respondido_ou_recusado(self):
        self.escrever(self.item("1", 1), self.item("2", 2))
        responder.registrar(self.pasta, {"id": "2", "o_que": "nao_serve"})
        item = self.itens()[0]
        pedido = {"id": "1", "o_que": "recusada", "tipo": "reply", "versao": item["versoes"]["reply"]}
        responder.registrar(self.pasta, pedido | {"texto": "", "rascunho": item["rascunhos"]["reply"]})
        self.assertEqual(responder.tratados(self.pasta), {"fechados": {"2"}, "recusadas": {("1", "reply")}})
