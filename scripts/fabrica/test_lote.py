import unittest
from unittest import mock

from scripts.fabrica import check_da_porta, lote, mesclar
from scripts.fabrica.github_de_ensaio import HEAD, REPO
from scripts.fabrica.test_mesclar import Base

B, C = "b" * 40, "c" * 40
VEZ = {5: ("9", HEAD), 6: ("10", B), 7: ("11", C)}


class Lote(Base):
    def setUp(self):
        super().setUp()
        for numero, (corrida, head) in VEZ.items():
            if numero != 5:
                self.github.pr(numero, head)
                self.porta("success", head=head)
            self.rodar(lote.esperar, NUMERO=str(numero), HEAD=head, GITHUB_RUN_ID=corrida)
            self.github.corridas_vivas.add(corrida)

    def vez(self, numero):
        corrida, head = VEZ[numero]
        self.rodar(NUMERO=str(numero), HEAD=head, GITHUB_RUN_ID=corrida)

    def somas(self):
        return [soma for fluxo, soma, _ in self.github.disparos if fluxo == "freios.yml"]

    def test_as_tres_entram_com_um_teste_so_e_a_vez_das_outras_termina_bem(self):
        for numero in VEZ:
            self.vez(numero)
        self.assertEqual(self.github.ramos, {"main": "m0+a+b+c"})
        self.assertEqual(self.somas(), ["m0+a+b+c"])
        self.assertEqual({um["conclusion"] for um in self.github.checks["m0+a+b+c"]}, {"success"})

    def test_lote_que_falha_vai_uma_a_uma_e_so_a_culpada_sai(self):
        self.github.resultado |= {"m0+a+b+c": "failure", "m0+a+b": "failure"}
        self.vez(5)
        with self.assertRaises(mesclar.Vermelha):
            self.vez(6)
        self.vez(7)
        self.assertEqual(self.github.ramos, {"main": "m0+a+c"})
        self.assertEqual(self.somas(), ["m0+a+b+c", "m0+a", "m0+a+b", "m0+a+c"])
        self.assertEqual(self.github.rotulos[6], ["fabrica:corrigir"])

    def test_quem_da_conflito_no_lote_espera_a_propria_vez(self):
        self.github.conflitos = {B}
        self.vez(5)
        self.assertEqual(self.github.ramos, {"main": "m0+a+c"})
        self.assertEqual(self.github.rotulos[6], ["fabrica:na-fila-esperando-checks"])

    def fora_do_lote(self):
        self.vez(5)
        self.assertEqual(self.github.ramos["main"], "m0+a+c")
        self.assertEqual(self.github.prs[6]["state"], "open")

    def test_execucao_cancelada_fica_fora(self):
        self.github.corridas_vivas.remove("10")
        self.fora_do_lote()

    def sem_volta(self):
        self.github.checks[B] = [um for um in self.github.checks[B] if um["name"] != lote.NOME]

    def test_one_way_nunca_vai_no_lote_de_outra(self):
        self.sem_volta()
        self.fora_do_lote()

    def test_one_way_na_vez_dela_nao_puxa_outras(self):
        self.sem_volta()
        self.vez(6)
        self.assertEqual(self.github.ramos["main"], "m0+b")

    def test_commit_que_ja_esta_na_main_termina_bem_sem_testar(self):
        self.github.ramos["main"] = "m0+a"
        self.github.somente_a_ref = True
        self.vez(5)
        self.assertEqual((self.github.ramos["main"], self.somas()), ("m0+a", []))

    def test_pr_que_entrou_com_outro_commit_nao_passa_por_esta_vez(self):
        self.vez(5)
        self.github.disparos.clear()
        self.assertIn("mudou depois", self.recusada(NUMERO="7", HEAD="e" * 40))

    def test_check_vermelho_de_uma_do_lote_nao_vira_verde_na_soma(self):
        self.github.check(B, mesclar.REGISTRO, "failure")
        mesclar.levar_os_checks(REPO, [HEAD, B], "s", False)
        self.assertEqual(check_da_porta.ultimos(REPO, "s")[mesclar.REGISTRO]["conclusion"], "failure")

    def test_sem_porta_fica_fora(self):
        self.porta("failure", head=B)
        self.fora_do_lote()

    def test_check_vermelho_fica_fora(self):
        self.github.check(B, "Freios", "failure")
        self.fora_do_lote()

    def test_sem_etiqueta_fica_fora(self):
        self.github.rotulos[6] = []
        self.fora_do_lote()

    def test_companheira_que_muda_durante_o_teste_nao_entra_e_as_outras_seguem(self):
        original = mesclar.testar

        def muda(*args):
            self.github.rotulos[6] = []
            original(*args)

        with mock.patch.object(mesclar, "testar", muda):
            self.vez(5)
        self.assertNotIn("+b", self.github.ramos["main"])
        self.assertIn("m0+a", self.github.ramos["main"])

    def test_o_lote_tem_tamanho_maximo(self):
        with mock.patch.object(lote, "MAXIMO", 2):
            self.vez(5)
        self.assertEqual(self.github.ramos["main"], "m0+a+b")


class MesmaArvore(Base):
    def test_arvore_ja_testada_nao_testa_de_novo_e_leva_os_checks(self):
        self.github.em_dia = True
        self.rodar()
        self.assertEqual((self.github.ramos["main"], self.github.disparos), ("m0+a", []))
        checks = check_da_porta.ultimos(REPO, "m0+a")
        self.assertEqual(
            {nome: um["conclusion"] for nome, um in checks.items()}, dict.fromkeys(mesclar.EXIGIDOS, "success")
        )

    def test_arvore_igual_com_check_faltando_nao_entra(self):
        self.github.em_dia = True
        self.github.check(HEAD, "Testes (3 de 4)", "failure")
        self.recusada()

    def test_main_que_andou_testa_a_soma_nova(self):
        self.github.em_dia, self.github.antes_de_avancar = True, [lambda: self.github.ramos.update(main="m1")]
        self.rodar()
        self.assertEqual([soma for _, soma, _ in self.github.disparos], ["m1+a"])


if __name__ == "__main__":
    unittest.main()
