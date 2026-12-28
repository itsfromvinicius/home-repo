import unittest
from unittest import mock

from scripts.freios import registro_da_pr

REPO = "dono/home-repo"
ISSUE = f"https://github.com/{REPO}/issues/12"


class Referencias(unittest.TestCase):
    def test_refs_exige_issue_existente_na_api(self):
        cliente = mock.Mock(repositorio=REPO)
        cliente.pedir.return_value = {"number": 12}
        registro_da_pr.exigir_refs(cliente, f"Refs {ISSUE}")
        cliente.pedir.assert_called_once_with("GET", "issues/12")
        cliente.pedir.return_value = {"number": 856, "pull_request": {}}
        with self.assertRaisesRegex(registro_da_pr.ErroDoGitHub, "PR"):
            registro_da_pr.exigir_refs(cliente, f"Refs https://github.com/{REPO}/issues/856")
        cliente.pedir.side_effect = registro_da_pr.ErroDoGitHub("404")
        with self.assertRaisesRegex(registro_da_pr.ErroDoGitHub, "404"):
            registro_da_pr.exigir_refs(cliente, f"Refs {ISSUE}")

    def test_registro_consulta_a_issue_mas_nao_uma_url_de_fora(self):
        dados = {"corpo": f"Refs {ISSUE}\nRefs https://github.com/fora/repo/issues/1"}
        with (
            mock.patch.object(registro_da_pr, "Cliente") as cliente,
            mock.patch.object(registro_da_pr, "ler_pr", return_value=dados),
            mock.patch.object(registro_da_pr, "pr_lida"),
        ):
            cliente.return_value.repositorio = REPO
            cliente.return_value.pedir.return_value = {"number": 12}
            registro_da_pr.ler_da_api({"PR": "9", "GITHUB_REPOSITORY": REPO})
            cliente.return_value.pedir.assert_called_once_with("GET", "issues/12")
