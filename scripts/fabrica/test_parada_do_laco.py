import unittest

from scripts.fabrica import test_passo
from scripts.fabrica.atualiza_pr import impedimento
from scripts.fabrica.test_passo import HEAD, REPO


class Parada(unittest.TestCase):
    def setUp(self):
        self.caso = test_passo.Passo()
        self.caso.setUp()
        self.github = self.caso.github

    def test_merge_recusado_pelo_github_nao_fica_calado(self):
        self.caso.recusa = (1, "GraphQL: Pull request Auto merge is not allowed for this repository")
        self.caso.rodar()
        self.assertEqual("agent:blocked", self.caso.feitos[1][-1])
        self.assertIn("Auto merge is not allowed", self.caso.feitos[2][-1])

    def test_conflito_com_clean_espera_atualizacao_sem_etiqueta_de_parada(self):
        self.github.pr["mergeable"] = False
        self.assertIn(": esperar ", self.caso.rodar(FABRICA_ATUALIZA="tudo"))
        self.assertEqual([], self.caso.feitos)
        self.assertIn(": pessoa ", self.caso.rodar(FABRICA_ATUALIZA="limpas"))
        self.caso.parou("conflito")
        self.assertIn("chief", self.caso.feitos[1][-1])

    def test_so_conflito_recuperavel_fica_livre_para_atualizacao(self):
        detalhe = {"headRefOid": HEAD, "mergeStateStatus": "DIRTY"}
        self.github.pr["mergeable"] = False
        self.github.revisoes = []
        self.caso.rodar(FABRICA_ATUALIZA="tudo")
        self.assertEqual([], self.caso.feitos)
        self.assertIsNone(impedimento(self.github.pr, detalhe, "main", REPO))
        self.github.arquivos = [{"filename": ".github/exemplo.yml"}]
        self.caso.rodar(FABRICA_ATUALIZA="tudo")
        self.caso.parou("manual")
        self.assertIn("chief", self.caso.feitos[1][-1])
        self.assertIn(".github/exemplo.yml", self.caso.feitos[1][-1])
        self.github.pr["labels"].append({"name": self.caso.feitos[0][-1]})
        self.assertIsNotNone(impedimento(self.github.pr, detalhe, "main", REPO))

    def test_parada_indica_o_arquivo_e_o_responsavel(self):
        for arquivo in ("scripts/crew_x.py", "scripts/posts_x/api.py", "CODING_STANDARDS.md"):
            self.caso.feitos = []
            self.github.arquivos = [{"filename": arquivo}]
            self.caso.rodar()
            self.caso.parou("manual")
            self.assertIn(arquivo, self.caso.feitos[1][-1])
            self.assertIn("chief", self.caso.feitos[1][-1])
