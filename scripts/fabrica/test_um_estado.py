from unittest.mock import patch

from scripts.fabrica import atualiza_aviso, estado, laco
from scripts.fabrica import atualiza_pr as pr
from scripts.fabrica.apoio_atualiza_pr import AtualizaLocal

VELHA = "agent:conflito"


class UmEstado(AtualizaLocal):
    def trocas(self):
        feitas = [c.args for c in self.gh.call_args_list if c.args[:2] == ("pr", "edit")]
        self.gh.reset_mock()
        return [(args[-2].removeprefix("--").removesuffix("-label"), args[-1]) for args in feitas]

    def test_quem_pede_a_revisao_tira_a_marca_do_conflito_no_mesmo_passo(self):
        head = self.abrir(1, etiquetas=("agent:in-progress", VELHA))
        pr.pedir_revisao(self.cliente, 1, "ramo-1", head)
        feitas = self.trocas()
        self.assertEqual(feitas[0], ("add", "agent:review"))
        self.assertIn(("remove", VELHA), feitas)

    def test_em_conflito_a_pr_bloqueada_fica_com_um_estado_so(self):
        self.abrir(1, "compartilhado.txt", estado="DIRTY", etiquetas=("agent:blocked", VELHA))
        self.principal("compartilhado.txt")
        with patch.object(pr.estado, "registrar") as historico:
            self.rodada()
        esperadas = [("add", "agent:update-branch"), ("remove", "agent:blocked"), ("remove", VELHA)]
        self.assertEqual(self.trocas(), esperadas)
        self.assertEqual(historico.call_args.args[1:3], (1, "Liberação"))

    def test_outro_estado_retira_o_pedido_de_atualizacao(self):
        feitas = []
        atuais = {"agent:update-branch"}
        estado.trocar(atuais, "agent:review", lambda por, nome: feitas.append((por, nome)))
        self.assertEqual(feitas, [(True, "agent:review"), (False, "agent:update-branch")])

    def test_pergunta_ao_dono_nao_conta_como_estado_do_robo(self):
        self.abrir(1, estado="DIRTY", etiquetas=("needs-a-human", "agent:update-branch"))
        self.rodada()
        self.assertEqual(self.trocas(), [])

    def test_marca_velha_nao_segura_a_mescla(self):
        item = {"labels": [{"name": VELHA}], "mergeable": False}
        self.assertFalse(atualiza_aviso.segura_o_laco(item, "ci"))
        self.assertNotIn(VELHA, laco.OCUPADA)


if __name__ == "__main__":
    import unittest

    unittest.main()
