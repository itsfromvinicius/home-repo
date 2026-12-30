import json
import unittest

from falsos_fornecedores import CONTA, D
from test_comprar import ComLoja

HOSTINGER, CLOUDFLARE = "/api/domains/v1/portfolio", CONTA + "registrations"


class Pergunta(ComLoja):
    def test_a_pergunta_mostra_total_renovacao_fornecedor_e_nao_compra(self):
        self.ligar(hostinger=599)
        self.assertEqual((self.comprar(), self.loja.compras()), (5, []), self.saida)
        pergunta = self.perguntas()[-1]
        self.assertEqual(pergunta["titulo"], "Comprar %s por até R$ 8,18?" % D)
        self.assertEqual([i["valor"] for i in pergunta["visual"]["itens"]], ["R$ 8,18", "R$ 119,28"])
        self.assertEqual((pergunta["tipo"], pergunta["para"]), ("gasto", "dono"))
        self.assertIn("Hostinger", pergunta["motivo"])
        self.assertIn("renovação desligada", pergunta["efeito"])

    def test_sem_o_sim_do_botao_nada_e_comprado(self):
        self.ligar()
        self.assertEqual(self.comprar(), 5, self.saida)
        codigo = self.perguntas()[-1]["id"]
        self.assertEqual(self.comprar("--decisao", codigo), 6)
        self.responder(texto="pode comprar")
        self.assertEqual(self.comprar("--decisao", codigo), 6)
        self.assertEqual(self.comprar("--decisao", "D999"), 6)
        self.assertEqual(self.loja.compras(), [])

    def test_resposta_nao_comprar_e_sim_desfeito_nao_compram(self):
        self.ligar()
        self.comprar()
        codigo = self.responder(opcao="Não comprar")
        self.assertEqual(self.comprar("--decisao", codigo), 6)
        self.comprar()
        codigo = self.responder(opcao="Comprar")
        self.crew("desfazer", {"id": codigo, "versao": self.perguntas()[-1]["answered_at"]})
        self.assertEqual((self.comprar("--decisao", codigo), self.loja.compras()), (6, []), self.saida)

    def test_preco_menor_compra_uma_vez_mesmo_rodando_de_novo(self):
        self.ligar()
        self.comprar()
        codigo = self.responder(opcao="Comprar")
        self.loja.opcoes["hostinger"] = 999
        self.assertEqual([self.comprar("--decisao", codigo), self.comprar("--decisao", codigo)], [0, 0], self.saida)
        self.assertEqual(self.loja.compras(), [HOSTINGER])

    def test_sim_com_texto_do_dono_junto_nao_compra(self):
        self.ligar()
        self.comprar()
        codigo = self.responder(opcao="Comprar", texto="só depois de eu falar")
        self.assertEqual((self.comprar("--decisao", codigo), self.loja.compras()), (6, []), self.saida)
        self.assertIn("só depois de eu falar", self.saida)

    def test_sim_que_nao_veio_do_botao_nao_compra(self):
        self.ligar()
        self.comprar()
        codigo = self.responder(opcao="Comprar")
        with open(self.raiz / "crew/decisions.jsonl", "a") as decisoes:
            decisoes.write(json.dumps({"id": codigo, "via": "terminal"}) + "\n")
        self.assertEqual((self.comprar("--decisao", codigo), self.loja.compras()), (6, []), self.saida)

    def test_total_ou_preco_base_maior_depois_do_sim_nao_compra(self):
        for opcao, valor, dolar in (("dolar", "7.50", "7.50"), ("cloudflare", "9.00", "4.00")):
            with self.subTest(opcao):
                self.ligar(hostinger=5999)
                self.comprar()
                codigo = self.responder(opcao="Comprar")
                self.loja.opcoes.update({opcao: valor, "dolar": dolar})
                self.assertEqual((self.comprar("--decisao", codigo), self.loja.compras()), (4, []), self.saida)

    def test_preco_maior_depois_do_sim_nao_compra_e_pergunta_de_novo(self):
        self.ligar(hostinger=5999)
        self.comprar()
        codigo = self.responder(opcao="Comprar")
        self.loja.opcoes["cloudflare"] = "9.00"
        self.assertEqual((self.comprar("--decisao", codigo), self.loja.compras()), (4, []), self.saida)
        pergunta = self.perguntas()[-1]
        self.assertEqual((pergunta["status"], pergunta["id"] != codigo), ("open", True))
        self.loja.opcoes["cloudflare"] = "8.00"
        self.assertEqual((self.comprar("--decisao", codigo), self.loja.compras()), (6, []), self.saida)

    def test_preco_maior_na_hostinger_depois_do_sim_nao_compra(self):
        self.ligar(hostinger=599)
        self.comprar()
        codigo = self.responder(opcao="Comprar")
        self.loja.opcoes["hostinger"] = 600
        self.assertEqual((self.comprar("--decisao", codigo), self.loja.compras()), (4, []), self.saida)

    def test_recusa_certa_pergunta_de_novo_e_o_novo_sim_compra(self):
        self.ligar(hostinger=5999, resposta_cf=400)
        self.assertEqual(self.comprar_com_sim(), 7, self.saida)
        pergunta = self.perguntas()[-1]
        self.assertEqual((pergunta["status"], pergunta["recommend"]), ("open", "Tentar de novo"))
        self.loja.opcoes["resposta_cf"] = 201
        codigo = self.responder(opcao="Tentar de novo")
        self.assertEqual(self.comprar("--decisao", codigo), 0, self.saida)
        self.assertEqual(self.loja.compras(), [CLOUDFLARE, CLOUDFLARE])


if __name__ == "__main__":
    unittest.main()
