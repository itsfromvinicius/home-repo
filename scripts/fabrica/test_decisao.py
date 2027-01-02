import unittest
from unittest import mock

from scripts.fabrica import decisao, destravar, paradas
from scripts.fabrica import diagnostico as d
from scripts.fabrica import test_rigor as base
from scripts.fabrica.test_passo import HEAD

CAMPOS = ("- Motivo: ", "- Quem resolve: ", "- Próxima ação: ", "- O que libera: ")


class Decisao(unittest.TestCase):
    def test_toda_causa_que_a_fabrica_nao_repete_tem_decisao_propria(self):
        self.assertEqual(set(d.DESTINOS) - destravar.REPETE, set(decisao.DECISOES))
        self.assertEqual(len(decisao.DECISOES), len({item.acao for item in decisao.DECISOES.values()}))
        do_dono = {causa for causa, item in decisao.DECISOES.items() if item.quem == "dono"}
        self.assertEqual({d.DECISAO, d.SEM_SIM}, do_dono)

    def test_impedimento_vale_antes_da_tentativa_gasta_e_esta_antes_da_causa(self):
        solta = d.Diagnostico(d.CONFLITO, "chave", "log")
        gasta = solta._replace(travada=True)
        self.assertEqual(decisao.IMPEDIDA, decisao.escolher(gasta, "há outra PR"))
        self.assertEqual(decisao.INVESTIGAR, decisao.escolher(gasta, None))
        self.assertEqual(decisao.DECISOES[d.CONFLITO], decisao.escolher(solta, None))

    def test_texto_traz_os_quatro_campos_em_ordem(self):
        linhas = decisao.em_texto("caiu", decisao.Decisao("chief", "Faça.", "isto.")).split("\n")
        self.assertEqual([c + v for c, v in zip(CAMPOS, ("caiu", "chief", "Faça.", "isto."), strict=True)], linhas)

    def test_texto_para_o_dono_traz_a_decisao_em_uma_linha(self):
        linhas = decisao.em_texto("caiu", decisao.Decisao("dono", "Gasta?\nSim ou não.", "x.")).split("\n")
        self.assertIn("- Decisão nova: Gasta? Sim ou não.", linhas)


class NaPr(unittest.TestCase):
    def test_cada_motivo_do_laco_traz_a_acao_dele(self):
        casos = {
            "teto de rodadas da PR atingido; confira o último parecer": "conserte à mão",
            "o registro de revisão diz Exige pessoa: sim": "Leve a pergunta do parecer ao dono",
            "o veredito deste commit não vale como achado a consertar": "Peça ao revisor um registro",
            "a execução falhou": "Veja a causa no comentário da execução",
        }
        for motivo, acao in casos.items():
            with self.subTest(motivo):
                api = base.Protegida(base.COMUM)
                paradas.parar(paradas.Alvo(api, 12, HEAD, mock.Mock()), motivo)
                (corpo,) = [item["body"] for item in api.comentarios]
                self.assertIn(motivo, corpo)
                self.assertIn(acao, corpo)
                self.assertTrue(all(campo in corpo for campo in CAMPOS), corpo)


if __name__ == "__main__":
    unittest.main()
