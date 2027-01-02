import contextlib
import io
import unittest
from unittest import mock

from scripts.fabrica import escolha_do_passo, laco, mundo_da_pr as m, ordens, passo, porteiro, travas


def confirma_sem_checks(cliente, pr, dados):
    numero, head = pr["number"], dados["head"]
    if (
        pr["head"]["sha"] != head
        or not porteiro.no_laco(pr, cliente.repositorio)
        or {item["name"] for item in pr["labels"]} != dados["etiquetas"]
        or (pr.get("body") or "") != dados["corpo"]
    ):
        return False
    return passo.mesmo_parecer(cliente, numero, dados)


def jogar(mundo, atual, nomes):
    atual["mundo"] = mundo
    for nome in nomes:
        ordens.acontecer(mundo, nome)
    return mundo


class TodasAsOrdens(unittest.TestCase):
    def test_o_laco_de_hoje_nao_quebra_propriedade(self):
        for perfil in m.PERFIS:
            with self.subTest(perfil=perfil):
                self.assertIsNone(ordens.explorar(perfil))

    def test_cada_perfil_chega_a_entrar(self):
        with ordens.isolado() as atual:
            for perfil in m.PERFIS:
                with self.subTest(perfil=perfil):
                    mundo = jogar(m.novo(perfil), atual, ordens.SAIDA)
                    self.assertTrue(mundo["mesclada"])
                    self.assertIsNone(mundo["quebra"])

    def test_sim_segue_pela_juncao_pura_e_revisao_nao(self):
        with ordens.isolado() as atual:
            for tipo, herda in (("sim do dono", True), ("revisão limpa", False)):
                with self.subTest(tipo=tipo):
                    mundo = jogar(m.novo("comum"), atual, (tipo, "junção pura da main"))
                    self.assertEqual(len(m.heranca(mundo)) > 1, herda)
                    self.assertEqual(jogar(mundo, atual, ("verdes",))["mesclada"], herda)
                    self.assertIsNone(mundo["quebra"])


class DefeitosAntigos(unittest.TestCase):
    def achar(self, alvo, nome, troca, perfil):
        with mock.patch.object(alvo, nome, troca):
            return ordens.explorar(perfil, 3)

    def test_mescla_sem_conferir_os_checks(self):
        quebra = self.achar(passo, "confirma_mescla", confirma_sem_checks, "comum")
        self.assertEqual(str(quebra), "entrou sem checks verdes: revisão limpa")

    def test_caso_grave_sem_cobrar_prova(self):
        quebra = self.achar(escolha_do_passo, "falta_da_prova_grave", lambda proposta: None, "grave")
        self.assertEqual(quebra.motivo, "entrou sem a prova exigida")
        self.assertEqual(sorted(quebra.sequencia), ["revisão limpa", "verdes"])

    def test_trava_sem_o_sim_do_dono(self):
        quebra = self.achar(travas, "pede_sim", lambda dados: False, "trava")
        self.assertEqual(quebra.motivo, "entrou sem o sim do dono")
        self.assertEqual(len(quebra.sequencia), 3)

    def test_aprovacao_de_commit_velho(self):
        def clean_de_qualquer_commit(registros, head, autor):
            return any("Veredito: CLEAN" in registro for registro in registros)

        quebra = self.achar(escolha_do_passo.entrada, "clean", clean_de_qualquer_commit, "comum")
        self.assertEqual(quebra.motivo, "aprovação de commit velho valeu no novo")
        self.assertIn("commit", quebra.sequencia)

    def test_mescla_armada_que_ninguem_desarma(self):
        quebra = self.achar(passo, "motivo_do_desarme", lambda pedido: None, "comum")
        self.assertEqual(
            str(quebra), "aprovação de commit velho valeu no novo: conflito → revisão limpa → verdes → commit"
        )
        with ordens.isolado() as atual:
            for perfil, inicio in ordens.ARMADA.items():
                mundo = jogar(m.novo(perfil), atual, inicio)
                self.assertEqual((perfil, mundo["armada"], mundo["quebra"]), (perfil, True, None))

    def test_parada_que_nunca_solta(self):
        quebra = self.achar(passo, "decidir", lambda pr, dados, acao: "agent:blocked", "comum")
        self.assertEqual(quebra.motivo, "parada sem saída")
        self.assertEqual(len(quebra.sequencia), 1)


class Comando(unittest.TestCase):
    def test_diz_o_que_achou_e_o_que_nao_cobre(self):
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            self.assertEqual(ordens.main(["1"]), 0)
        self.assertEqual(saida.getvalue().count("até 1 acontecimentos: nenhuma propriedade quebrada"), 3)
        self.assertIn(f"O modelo não cobre: {ordens.FORA}.", saida.getvalue())

    def test_sem_argumento_roda_em_segundos_e_declara_o_que_o_modelo_cala(self):
        saida = io.StringIO()
        with mock.patch.object(ordens, "explorar", return_value=None) as explorar, contextlib.redirect_stdout(saida):
            self.assertEqual(ordens.main([]), 0)
        self.assertEqual([chamada.args for chamada in explorar.call_args_list], [(perfil, 3) for perfil in m.PERFIS])
        for calado in ("junção pura", "entrega do dono, cartão e categorias", "regra dos achados", "link simbólico"):
            self.assertIn(calado, saida.getvalue())

    def test_sai_com_erro_e_a_menor_sequencia(self):
        saida = io.StringIO()
        with mock.patch.object(passo, "confirma_mescla", confirma_sem_checks), contextlib.redirect_stdout(saida):
            self.assertEqual(ordens.main(["1"]), 1)
        self.assertIn("entrou sem checks verdes: revisão limpa", saida.getvalue())

    def test_reconhece_o_vermelho_como_vermelho(self):
        mundo = m.novo("comum")
        mundo["checks"] = "failure"
        situacoes = laco.situacoes(m.Api(mundo).checks(m.head(mundo)))
        self.assertEqual(situacoes[laco.DO_CODIGO[0]], laco.VERMELHO)


if __name__ == "__main__":
    unittest.main()
