import unittest

from scripts.fabrica import diagnostico as d
from scripts.fabrica import tentativas


def tentativa(causa=d.PASSAGEIRA, chave="rede", pr="ramo-a", head="aaa"):
    return tentativas.Tentativa(pr, head, d.Diagnostico(causa, chave, ""))


def anotadas(*novas):
    historico = []
    for nova in novas:
        historico.append(tentativas.com_limite(nova, historico))
    return [t.achado.travada for t in historico]


class Limites(unittest.TestCase):
    def test_a_mesma_falha_duas_vezes_seguidas_nao_repete_igual(self):
        self.assertEqual([False, True], anotadas(tentativa(), tentativa(head="bbb")))

    def test_uma_tentativa_por_causa_no_mesmo_commit(self):
        self.assertEqual([False, True], anotadas(tentativa(), tentativa(chave="cota")))

    def test_cada_causa_para_no_seu_limite_por_pr(self):
        limites = {d.PASSAGEIRA: 3, d.RAMO_ATRASADO: 1, d.CONFLITO: 2, d.REPROVADO: 2}
        for causa, limite in limites.items():
            with self.subTest(causa):
                novas = [tentativa(causa, chave=str(n), head=str(n)) for n in range(limite + 2)]
                self.assertEqual([False] * limite + [True, True], anotadas(*novas))

    def test_tempo_esgotado_e_processo_morto_dividem_a_mesma_tentativa(self):
        tempo, morto = (d.TEMPO, "prazo-do-agente"), (d.MORTO, "morto-a-forca")
        for antes, depois in ((tempo, morto), (morto, tempo)):
            for head in ("aaa", "bbb"):
                with self.subTest(antes=antes[0], head=head):
                    self.assertEqual([False, True], anotadas(tentativa(*antes), tentativa(*depois, head=head)))

    def test_pergunta_ao_dono_nao_depende_da_retomada_e_repetida_investiga(self):
        geral, pasta, decisao = (
            tentativa(d.SEM_COMMIT, chave=f"sem-commit{fim}") for fim in ("", "-pasta-so-leitura", "-falta-decisao")
        )
        for antes in (geral, pasta):
            self.assertEqual([False, False, True], anotadas(antes, decisao, decisao))
        self.assertEqual([False, False], anotadas(decisao, geral))

    def test_sem_commit_de_novo_e_a_mesma_falha_com_outro_motivo(self):
        geral, pasta = tentativa(d.SEM_COMMIT, "sem-commit"), tentativa(d.SEM_COMMIT, "sem-commit-pasta-so-leitura")
        for antes, depois in ((geral, pasta), (pasta, geral), (geral, geral)):
            self.assertTrue(tentativas.mesma_falha(depois, [antes]))
            self.assertEqual([False, True], anotadas(antes, depois))
        self.assertFalse(tentativas.mesma_falha(geral, [tentativa(d.SEM_COMMIT, "sem-commit-outra-pr-12")]))

    def test_outra_pr_tem_a_propria_conta(self):
        self.assertEqual([False, False], anotadas(tentativa(), tentativa(pr="ramo-b")))

    def test_outra_causa_nao_gasta_o_limite(self):
        conflito = tentativa(d.CONFLITO, chave="conflito")
        self.assertEqual([False, False], anotadas(tentativa(), conflito))

    def test_so_a_ultima_chave_igual_para(self):
        novas = tentativa(head="1"), tentativa(chave="cota", head="2"), tentativa(head="3")
        self.assertEqual([False, False, False], anotadas(*novas))

    def test_causa_anterior_na_ordem_alfabetica_nao_gasta_o_limite(self):
        conflito = tentativa(d.CONFLITO, chave="conflito")
        self.assertEqual([False, False], anotadas(conflito, tentativa()))

    def test_commit_e_pr_maiores_na_ordem_alfabetica_nao_contam(self):
        for anterior in (tentativa(head="zzz", chave="cota"), tentativa(pr="ramo-z")):
            with self.subTest(anterior):
                self.assertFalse(tentativas.com_limite(tentativa(), [anterior]).achado.travada)

    def test_historico_ja_acima_dos_limites_tambem_para(self):
        no_commit = [tentativa(chave=str(n)) for n in range(2)]
        na_pr = [tentativa(chave=str(n), head=str(n)) for n in range(4)]
        for historico in (no_commit, na_pr):
            with self.subTest(len(historico)):
                self.assertTrue(tentativas.com_limite(tentativa(), historico).achado.travada)

    def test_tentativa_travada_leva_ao_chief(self):
        achado = tentativas.com_limite(tentativa(), [tentativa()]).achado
        self.assertEqual(d.DESTINOS[d.DESCONHECIDA], achado.destino)
        self.assertEqual(d.PASSAGEIRA, achado.causa)

    def test_o_que_nao_repete_nem_mexe_na_pr_nao_trava(self):
        for causa in (d.DEFEITO, d.DECISAO, d.DESCONHECIDA):
            with self.subTest(causa):
                self.assertEqual([False, False], anotadas(tentativa(causa), tentativa(causa)))


if __name__ == "__main__":
    unittest.main()
