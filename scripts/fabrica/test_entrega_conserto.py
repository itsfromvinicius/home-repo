import os
import shutil
import unittest
from unittest.mock import patch

from scripts.fabrica import entrega, test_entrega

CONSERTO = "o/r/.github/workflows/agent-implement-pr.yml@refs/heads/main"


class Conserto(unittest.TestCase):
    setUp = test_entrega.Entrega.setUp
    git = test_entrega.Entrega.git
    commit = test_entrega.Entrega.commit
    passar = test_entrega.Entrega.passar
    saida = test_entrega.Entrega.saida
    trazer_main_confiavel = test_entrega.Entrega.trazer_main_confiavel

    def recusar_conserto_em(self, arquivo):
        os.chdir(self.raiz / "origem")
        self.git("reset", "-q", "--hard", self.base)
        self.commit(arquivo, "x\n")
        self.git("rm", "-q", arquivo)
        self.git("commit", "-qm", "desfaz")
        with self.assertRaisesRegex(entrega.Recusa, arquivo.split("/")[0]):
            self.passar()
        shutil.rmtree(self.raiz / "pacote")

    def test_conserto_na_pr_nao_toca_o_que_e_so_do_chief(self):
        arquivos = (".githooks/x", ".claude/settings.json", "scripts/freios/x.py", "scripts/fabrica/passo.py")
        with patch.dict(os.environ, {"GITHUB_WORKFLOW_REF": CONSERTO}):
            for arquivo in (*arquivos, ".github/workflows/x.yml"):
                with self.subTest(arquivo=arquivo):
                    self.recusar_conserto_em(arquivo)

    def test_conserto_na_pr_entrega_o_que_o_robo_pode_mudar(self):
        self.commit("scripts/fabrica/x.py", "x\n")
        novo = self.commit("scripts/mutar/equivalentes.json", "{}\n")
        with patch.dict(os.environ, {"GITHUB_WORKFLOW_REF": CONSERTO}):
            self.passar()
        self.assertEqual(f"head={novo}\nworkflow_refused=\n", self.saida())

    def test_conserto_na_pr_aceita_o_merge_limpo_da_main_com_trava(self):
        self.trazer_main_confiavel("scripts/freios/novo.py")
        novo = self.git("rev-parse", "HEAD")
        with patch.dict(os.environ, {"GITHUB_WORKFLOW_REF": CONSERTO}):
            self.passar()
        self.assertEqual(f"head={novo}\nworkflow_refused=\n", self.saida())
