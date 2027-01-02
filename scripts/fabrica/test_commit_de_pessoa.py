import contextlib
import io
import unittest
from unittest.mock import patch

from scripts.fabrica import entrada, passo
from scripts.fabrica.test_passo import HEAD, SEM_PROVA, VELHO, GitHub, registro

PESSOA = {"name": "vinicius", "email": "pessoa@example.org"}


class CodigoDePessoa(GitHub):
    def __init__(self):
        super().__init__()
        self.pr["body"] = SEM_PROVA
        self.revisoes = [dict(registro(VELHO), commit_id=VELHO)]
        self.execucoes = {"agent-review.yml": ["success"] * 2, "agent-implement-pr.yml": []}
        self.revisado = VELHO

    def pedir(self, metodo, caminho, corpo=None):
        if metodo != "GET":
            return None
        if caminho.startswith("compare/"):
            return self.comparar(caminho.endswith(HEAD))
        return super().pedir(metodo, caminho, corpo)

    def comparar(self, novo):
        commit = {"sha": HEAD, "commit": {"author": PESSOA, "committer": PESSOA, "message": "ajuste"}}
        linhas = [{"filename": "scripts/x.py", "patch": "+novo"}]
        return {"total_commits": int(novo), "commits": [commit][:novo], "files": linhas[:novo]}


class CommitDePessoa(unittest.TestCase):
    def test_codigo_sem_prova_depois_de_duas_revisoes_pede_teste_e_nao_mescla(self):
        api = CodigoDePessoa()
        with (
            patch.object(passo, "exigir") as gh,
            patch.object(entrada, "permissao_por_id", return_value="write"),
            patch("scripts.freios.registro_da_pr.entrada_na_base", return_value="2025-01-01"),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            passo.automatico(api, 12, "agent-review.yml", HEAD)
        chamadas = [chamada.args for chamada in gh.call_args_list]
        self.assertNotIn("merge", [um[1] for um in chamadas])
        self.assertEqual(
            ["agent:implement"], [um[um.index("--add-label") + 1] for um in chamadas if "--add-label" in um]
        )


if __name__ == "__main__":
    unittest.main()
