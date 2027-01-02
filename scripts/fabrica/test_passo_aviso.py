import unittest

from scripts.fabrica import paradas
from scripts.fabrica.test_passo import HEAD, Ensaios, simulado


class EnsaioDoAvisoDeParada(Ensaios, unittest.TestCase):
    def operar(self, github):
        alvo = paradas.Alvo(github, 12, HEAD, github.gh)
        paradas.explicar(alvo, github.pedir("GET", "pulls/12"), True)

    def test_um_comentario_na_pr_certa_apesar_do_corte(self):
        github = simulado()
        self.cortar_e_repetir(github)
        ((verbo, destino, corpo),) = github.efeitos
        self.assertEqual(("POST", "issues/12/comments"), (verbo, destino))
        self.assertEqual([corpo["body"]], [um["body"] for um in github.todas("issues/12/comments")])

    def test_aviso_antigo_e_editado_no_lugar(self):
        antigo = {"id": 5, "body": f"{paradas.MARCA}\nvelho", "user": {"login": "github-actions[bot]"}}
        github = simulado(comentarios=[antigo])
        self.cortar_e_repetir(github)
        ((verbo, destino, corpo),) = github.efeitos
        self.assertEqual(("PATCH", "issues/comments/5"), (verbo, destino))
        self.assertEqual([dict(antigo, body=corpo["body"])], github.todas("issues/12/comments"))

    def test_editar_o_comentario_de_uma_pr_nao_toca_no_da_outra(self):
        github = simulado()
        github.recursos["issues/13/comments"] = []
        for numero in (12, 13):
            github.pedir("POST", f"issues/{numero}/comments", {"body": f"PR {numero}"})
        (da_outra,) = github.todas("issues/13/comments")
        github.pedir("PATCH", f"issues/comments/{da_outra['id']}", {"body": "editado"})
        self.assertEqual(["PR 12"], [um["body"] for um in github.todas("issues/12/comments")])
        self.assertEqual(["editado"], [um["body"] for um in github.todas("issues/13/comments")])
