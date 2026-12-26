import unittest

from falsos_fornecedores import CONTA, D
from test_comprar import ComLoja

LEITURAS = {
    ("GET", "/cf/accounts?per_page=1"),
    ("GET", "/cf/zones?per_page=1"),
    ("POST", CONTA + "domain-check"),
    ("GET", "/cf/accounts/c1/billing/profile"),
    ("GET", "/api/domains/v1/portfolio"),
    ("POST", "/api/domains/v1/availability"),
    ("GET", "/api/billing/v1/subscriptions"),
    ("GET", "/api/billing/v1/catalog?category=DOMAIN"),
    ("GET", "/api/billing/v1/payment-methods"),
    ("GET", "/api/domains/v1/whois"),
}


class Conferir(ComLoja):
    def test_so_le_e_nao_mostra_chave_nem_nome_de_dominio_da_conta(self):
        self.ligar()
        self.assertEqual(self.comprar("--conferir"), 0, self.saida)
        self.assertEqual({c[:2] for c in self.loja.chamadas} - LEITURAS, set())
        self.assertNotIn("falso", self.saida)
        self.assertNotIn(D, self.saida)
        self.assertIn("cartões válidos: 1", self.saida)
        self.assertIn(".localhost: registrável=True", self.saida)

    def test_uma_conta_fora_do_ar_nao_esconde_a_outra(self):
        self.ligar(hostinger_fora=True)
        self.assertEqual(self.comprar("--conferir"), 7)
        self.assertIn("hostinger cartão: não li", self.saida)
        self.assertIn("cloudflare cartão: perfil de cobrança: existe", self.saida)


if __name__ == "__main__":
    unittest.main()
