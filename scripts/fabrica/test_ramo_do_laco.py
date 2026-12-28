import unittest
from unittest import mock

from scripts.fabrica import passo
from scripts.fabrica.test_passo import HEAD, GitHub


class Ramo(unittest.TestCase):
    def setUp(self):
        self.github = GitHub()

    def test_so_um_ramo_exato_e_sem_ambiguidade(self):
        ramo = "pi/a&b#9"
        self.github.pr["head"]["ref"] = ramo
        with mock.patch.object(self.github, "pedir", return_value=[self.github.pr] * 2) as pedir:
            self.assertIsNone(passo.pr_do_ramo(self.github, ""))
            pedir.assert_not_called()
            self.assertIsNone(passo.pr_do_ramo(self.github, ramo))
            self.assertIn("pi/a%26b%239&", pedir.call_args.args[1])
            pedir.return_value = [self.github.pr]
            self.assertIsNone(passo.pr_do_ramo(self.github, "pi/a"))

    def test_o_limite_conta_so_o_ramo_consultado(self):
        with mock.patch.object(self.github, "pedir", return_value={"workflow_runs": []}) as pedir:
            passo.execucoes(self.github, "agent-review.yml", "pi/a&b#9")
            self.assertIn("branch=pi/a%26b%239&", pedir.call_args.args[1])

    def test_rascunho_na_ultima_leitura_nao_entra(self):
        vez = passo.Vez(self.github, 12, HEAD, passo.laco.Estado(frozenset(), {}), "ligada")
        self.github.pr["draft"] = True
        with mock.patch.object(passo, "gh") as gh:
            passo.juntar(vez)
            gh.assert_not_called()
