import os
import shutil
import subprocess
import unittest
from unittest.mock import patch

from scripts.fabrica import entrega, rigor, test_entrega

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
        saida = self.saida()
        (self.raiz / "saida").unlink()
        self.assertIn("workflow_refused=true\n", saida)
        return saida

    def test_conserto_na_pr_nao_toca_o_que_e_so_do_chief(self):
        arquivos = (
            ".github/workflows/x.yml",
            ".githooks/x",
            ".claude/settings.json",
            "scripts/freios/x.py",
            "scripts/fabrica/entrega.py",
            "AGENTS.md",
            "CLAUDE.md",
            "CODING_STANDARDS.md",
            "projetos/x/AGENTS.md",
            ".agents/skills/x/SKILL.md",
            *(nome + "x" if nome.endswith("/") else nome for nome in rigor.FORA_DO_CONSERTO),
        )
        with patch.dict(os.environ, {"GITHUB_WORKFLOW_REF": CONSERTO}):
            for arquivo in arquivos:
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

    def test_recusa_diz_na_saida_quais_arquivos(self):
        with patch.dict(os.environ, {"GITHUB_WORKFLOW_REF": CONSERTO}):
            saida = self.recusar_conserto_em("scripts/fabrica/passo.py")
        self.assertIn("refused_folders=scripts/fabrica/passo.py\n", saida)

    def test_nome_estranho_nao_cria_outra_linha_na_saida(self):
        with patch.dict(os.environ, {"GITHUB_WORKFLOW_REF": CONSERTO}):
            saida = self.recusar_conserto_em(".agents/skills/a\nhead=falso`x`")
        self.assertEqual(3, len(saida.splitlines()))
        self.assertNotIn("`", saida)

    def test_merge_da_main_que_nao_da_para_conferir_e_recusado(self):
        for codigo in (0, 2, 128):
            erro = subprocess.CalledProcessError(codigo, "git", output="arvore\0")
            with (
                self.subTest(codigo),
                patch.object(entrega, "da_main", return_value=True),
                patch.object(entrega, "mexidos", return_value=[]),
                patch.object(entrega, "git", side_effect=erro),
                self.assertRaisesRegex(entrega.Recusa, "não consegui conferir"),
            ):
                entrega.mexidos_pelo_agente("c", ["a", "b"], "main")

    def test_conflito_com_a_main_conta_como_mexido(self):
        erro = subprocess.CalledProcessError(1, "git", output="arvore\0em-conflito.py\0")
        with patch.object(entrega, "da_main", return_value=True), patch.object(entrega, "mexidos", return_value=["x"]):
            with patch.object(entrega, "git", side_effect=erro):
                self.assertIn("em-conflito.py", entrega.mexidos_pelo_agente("c", ["a", "b"], "main"))
            with patch.object(entrega, "git", side_effect=AssertionError):
                self.assertEqual(["x"] * 3, entrega.mexidos_pelo_agente("c", ["a", "b", "d"], "main"))

    def test_merge_da_main_adulterado_e_recusado(self):
        self.trazer_main_confiavel("scripts/fabrica/passo.py")
        self.commit("scripts/fabrica/passo.py", "adulterado\n")
        self.git("reset", "-q", "--soft", "HEAD~1")
        self.git("commit", "-q", "--amend", "--no-edit")
        with (
            patch.dict(os.environ, {"GITHUB_WORKFLOW_REF": CONSERTO}),
            self.assertRaisesRegex(entrega.Recusa, "passo.py"),
        ):
            self.passar()

    def test_commit_sem_pai_conta_todos_os_arquivos(self):
        novo = self.commit("a/b.txt", "x")
        solto = self.git("commit-tree", f"{novo}^{{tree}}", "-m", "raiz")
        self.assertIn("a/b.txt", entrega.mexidos_pelo_agente(solto, [], "main"))
