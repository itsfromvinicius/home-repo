import contextlib
import io
import os
import subprocess
import types
import unittest

from scripts import crew_pasta, crew_worktree


class CriarWorktree(unittest.TestCase):
    def criar(self, resposta):
        chamadas = []

        def run(passo, comando):
            chamadas.append(comando)
            return "abc\n"

        dependencias = types.SimpleNamespace(ligar_ou_avisar=lambda arvore: chamadas.append(arvore) or resposta)
        crew_worktree.crew = types.SimpleNamespace(run=run, module=lambda nome: dependencias)
        self.addCleanup(setattr, crew_worktree, "crew", None)
        erro = io.StringIO()
        with contextlib.redirect_stderr(erro):
            sha = crew_worktree.criar("/repo", "pi/x", "/wt", "origin/main")
        return sha, chamadas, erro.getvalue()

    def test_a_worktree_nasce_ligada(self):
        sha, chamadas, erro = self.criar((True, "ligada"))
        self.assertEqual(sha, "abc")
        self.assertEqual(chamadas[0][3:5], ["worktree", "add"])
        self.assertEqual(chamadas[1], "/wt")
        self.assertEqual(erro, "")

    def test_falha_na_instalacao_avisa_e_o_worker_abre(self):
        sha, _, erro = self.criar((False, "FALHOU: sem rede"))
        self.assertEqual(sha, "abc")
        self.assertIn("sem rede", erro)


class RamoQueSobrou(unittest.TestCase):
    def setUp(self):
        pasta = crew_pasta.pasta_temporaria(self, "crew-worktree-")
        crew_pasta.ambiente_isolado(self)
        crew_pasta.sem_manutencao_do_git(pasta)
        self.repo, self.arvore = os.path.join(pasta, "repo"), os.path.join(pasta, "arvore")
        subprocess.run(["git", "init", "-q", "-b", "main", self.repo], check=True)
        self.commit("um")
        self.git("branch", "pi/x")
        self.commit("dois")
        self.meta = dict(name="t-x", branch="pi/x", base="main")

    def git(self, *args):
        return subprocess.run(
            ["git", "-C", self.repo, "-c", "user.name=t", "-c", "user.email=t@t", *args],
            check=True,
            capture_output=True,
            text=True,
        ).stdout

    def commit(self, texto):
        self.git("commit", "-q", "--allow-empty", "-m", texto)

    def escolher(self):
        with contextlib.redirect_stderr(io.StringIO()):
            crew_worktree.escolher_ramo(self.git, self.meta)
        self.git("worktree", "add", "-b", self.meta["branch"], self.arvore, "main")
        return self.meta["branch"]

    def test_sem_ramo_antigo_nada_muda(self):
        self.git("branch", "-D", "pi/x")
        self.assertEqual(self.escolher(), "pi/x")
        self.assertNotIn("ramo_antigo", self.meta)

    def test_ramo_ja_na_main_e_guardado_e_o_nome_volta_sem_o_historico_dele(self):
        antigo = self.git("rev-parse", "pi/x")
        self.git("branch", "guardado/pi/x")
        self.assertEqual(self.escolher(), "pi/x")
        self.assertEqual(self.git("rev-parse", "guardado/pi/x-2"), antigo)
        self.assertEqual(len(self.git("log", "-g", "--format=%gs", "refs/heads/pi/x").splitlines()), 1)
        self.assertNotIn("ramo_antigo", self.meta)

    def test_ramo_com_commit_fora_da_main_fica_e_a_tarefa_abre_com_outro_nome(self):
        self.git("checkout", "-q", "pi/x")
        self.commit("fora")
        antigo = self.git("rev-parse", "pi/x")
        self.git("checkout", "-q", "main")
        self.git("update-ref", "refs/remotes/origin/pi/x-2", "main")
        self.assertEqual(self.escolher(), "pi/x-3")
        self.assertEqual(self.git("rev-parse", "pi/x"), antigo)
        self.assertIn("tem commit fora de main", self.meta["ramo_antigo"])

    def test_ramo_aberto_em_outra_worktree_fica(self):
        self.git("worktree", "add", self.arvore + "-velha", "pi/x")
        self.assertEqual(self.escolher(), "pi/x-2")
        self.assertIn("está aberto em", self.meta["ramo_antigo"])

    def test_so_avisa_quando_o_nome_mudou(self):
        avisos = []
        conversa = types.SimpleNamespace(notice=lambda *a: avisos.append(a))
        crew_worktree.crew = types.SimpleNamespace(module=lambda nome: conversa)
        self.addCleanup(setattr, crew_worktree, "crew", None)
        crew_worktree.avisar_do_ramo(self.meta)
        crew_worktree.avisar_do_ramo(dict(self.meta, ramo_antigo="abri em outro"))
        self.assertEqual(avisos, [("t-x", "abri em outro")])


if __name__ == "__main__":
    unittest.main()
