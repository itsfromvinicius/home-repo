import unittest
from unittest import mock

from scripts.fabrica import entrada, passo
from scripts.fabrica.test_passo import FUSAO, HEAD, MUDANCAS, simulado

DIRETA = tuple(parte for parte in FUSAO if parte != "--auto")
RECUSA_DA_1278 = "GraphQL: Pull request Pull request is in clean status (enablePullRequestAutoMerge)"


class MesclaJaPronta(unittest.TestCase):
    def setUp(self):
        self.enterContext(mock.patch.object(entrada, "permissao_por_id", return_value="write"))
        self.pedidos = []

    def operar(self, github, recusa=RECUSA_DA_1278, durante=None, direta=(0, "")):
        def gh(*args):
            self.pedidos.append(args)
            if args == FUSAO:
                if durante:
                    durante(github.recursos)
                return 1, recusa
            if args == DIRETA and not direta[0]:
                github.recursos["pulls/12"].update(state="closed", merged=True)
            return direta if args == DIRETA else (0, "")

        with mock.patch.object(passo, "gh", gh):
            passo.automatico(github, 12, "synchronize", HEAD)

    def test_1278_mescla_direto_no_mesmo_sha_uma_vez(self):
        github = simulado()
        self.operar(github)
        self.assertEqual([FUSAO, DIRETA], self.pedidos)
        self.assertTrue(github.recursos["pulls/12"]["merged"])

    def test_outra_recusa_continua_falhando(self):
        with self.assertRaisesRegex(SystemExit, "unstable status"):
            self.operar(simulado(), recusa="Pull request is in unstable status")
        self.assertEqual([FUSAO], self.pedidos)

    def test_recusa_da_mescla_direta_nao_repete(self):
        with self.assertRaisesRegex(SystemExit, "head mudou"):
            self.operar(simulado(), direta=(1, "head mudou"))
        self.assertEqual([FUSAO, DIRETA], self.pedidos)

    def test_mudanca_no_meio_impede_a_mescla_direta(self):
        mudancas = {
            **MUDANCAS,
            "parecer retirado": lambda r: r["pulls/12/reviews"].clear(),
            "rascunho": lambda r: r["pulls/12"].update(draft=True),
            "check vermelho": lambda r: r[f"commits/{HEAD}/check-runs?per_page=100"]["check_runs"][0].update(
                conclusion="failure"
            ),
        }
        for nome, mudanca in mudancas.items():
            with self.subTest(nome):
                self.pedidos.clear()
                self.operar(simulado(), durante=mudanca)
                self.assertEqual([FUSAO], self.pedidos)


if __name__ == "__main__":
    unittest.main()
