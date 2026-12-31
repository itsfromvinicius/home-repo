import os
import runpy
import subprocess
import tempfile
import unittest
from pathlib import Path
from textwrap import dedent
from unittest import mock

from scripts.fabrica import selar

FLUXOS = Path(__file__).parents[2] / ".github/workflows"


class Conferencia(unittest.TestCase):
    def setUp(self):
        self.raiz = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.cima = self.raiz / "cima"
        self.copia = self.cima / "copia"
        self.pasta = self.copia / "scripts"
        self.pasta.mkdir(parents=True)
        self.arquivo = self.pasta / "x.py"
        self.arquivo.write_text("x\n")
        self.arquivo.chmod(0o444)
        for pasta in (self.pasta, self.copia, self.cima, self.raiz):
            pasta.chmod(0o555)
        self.addCleanup(subprocess.run, ["chmod", "-R", "u+w", str(self.raiz)], check=True)

    def achado(self):
        return selar.alteravel(self.copia, lambda c: c.is_relative_to(self.raiz) and os.access(c, os.W_OK))

    def test_tudo_protegido_passa(self):
        self.assertIsNone(self.achado())

    def test_cada_nivel_gravavel_reprova(self):
        for caminho in (self.arquivo, self.pasta, self.copia, self.cima, self.raiz):
            with self.subTest(caminho=caminho):
                modo = caminho.stat().st_mode
                caminho.chmod(modo | 0o200)
                self.assertEqual(caminho, self.achado())
                caminho.chmod(modo)

    def test_link_dentro_da_copia_reprova(self):
        self.pasta.chmod(0o755)
        (self.pasta / "atalho").symlink_to("x.py")
        self.pasta.chmod(0o555)
        self.assertEqual(self.pasta / "atalho", self.achado())

    def test_copia_que_e_um_link_reprova(self):
        atalho = self.raiz.parent / f"{self.raiz.name}-atalho"
        atalho.symlink_to(self.copia)
        self.addCleanup(atalho.unlink)
        self.assertEqual(atalho, selar.alteravel(atalho, lambda c: False))

    def test_copia_alcancada_por_uma_pasta_que_e_link_reprova(self):
        for nome in ("a-atalho", "z-atalho"):
            with self.subTest(nome=nome):
                self.raiz.chmod(0o755)
                (self.raiz / nome).symlink_to(self.cima)
                self.raiz.chmod(0o555)
                caminho = self.raiz / nome / "copia"
                self.assertEqual(caminho, selar.alteravel(caminho, lambda c: False))

    def test_dono_de_numero_maior_que_o_do_job_nao_conta(self):
        with mock.patch("os.getuid", return_value=-1):
            self.assertFalse(selar.pode_alterar(Path("/usr/bin")))

    def test_pasta_que_nao_se_le_para_a_conferencia(self):
        with self.assertRaises(OSError):
            selar.alteravel(self.raiz / "nao-existe", lambda c: False)

    def test_dono_ou_permissao_de_escrita_contam(self):
        self.assertTrue(selar.pode_alterar(self.arquivo))
        self.assertTrue(selar.pode_alterar(Path("/tmp")))
        self.assertFalse(selar.pode_alterar(Path("/usr/bin")))


class Preparo(unittest.TestCase):
    def setUp(self):
        self.raiz = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        (self.raiz / "bin").mkdir()
        (self.raiz / "bin/sudo").write_text('#!/bin/sh\n[ "$1" = "$FALHA" ] && exit 1\nexec "$@"\n')
        (self.raiz / "bin/sudo").chmod(0o755)
        (self.raiz / "repo/scripts").mkdir(parents=True)
        (self.raiz / "repo/scripts/x.py").write_text("x\n")
        for comando in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "um"]):
            subprocess.run(
                ["git", "-c", "user.name=a", "-c", "user.email=a@example.com", *comando],
                cwd=self.raiz / "repo",
                check=True,
            )
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.raiz / "repo")
        ambiente = {"PATH": f"{self.raiz / 'bin'}:{os.environ['PATH']}"}
        self.enterContext(mock.patch.dict(os.environ, ambiente))

    def test_copia_o_ref_sem_escrita_para_os_outros_e_para_o_job(self):
        copia = self.raiz / "copia"
        with self.assertRaisesRegex(SystemExit, f"::error::.*{copia}"):
            selar.selar("HEAD", copia)
        self.assertEqual("x\n", (copia / "scripts/x.py").read_text())
        self.assertEqual(0o644, (copia / "scripts/x.py").stat().st_mode & 0o777)
        self.assertEqual(0o755, (copia / "scripts").stat().st_mode & 0o777)

    def test_copia_protegida_segue(self):
        with mock.patch.object(selar, "alteravel", return_value=None):
            selar.selar("HEAD", self.raiz / "copia")

    def test_copia_que_ja_existe_para(self):
        (self.raiz / "copia").mkdir()
        with self.assertRaises(subprocess.CalledProcessError):
            selar.selar("HEAD", self.raiz / "copia")

    def test_copia_ou_permissao_que_falha_para(self):
        for programa in ("tar", "chmod"):
            with self.subTest(programa=programa), mock.patch.dict(os.environ, {"FALHA": programa}):
                with self.assertRaises(subprocess.CalledProcessError) as erro:
                    selar.selar("HEAD", self.raiz / programa)
                self.assertEqual(programa, erro.exception.cmd[1])

    def test_carregado_com_outro_nome_nao_prepara_nada(self):
        with mock.patch("sys.argv", ["selar.py", "nao-existe"]):
            for nome in ("A", "z"):
                runpy.run_path(str(Path(__file__).parent / "selar.py"), run_name=nome)

    def test_o_programa_usa_o_ref_pedido(self):
        with mock.patch("sys.argv", ["selar.py", "nao-existe"]):
            with self.assertRaises(subprocess.CalledProcessError) as erro:
                runpy.run_path(str(Path(__file__).parent / "selar.py"), run_name="__main__")
        self.assertIn("nao-existe", erro.exception.cmd)


class Transicao(unittest.TestCase):
    def rodar(self, fluxo, base_tem):
        raiz = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        repo, temporario = raiz / "repo", raiz / "temp"
        repo.mkdir()
        temporario.mkdir()

        def git(*args):
            nomes = ("-c", "user.name=a", "-c", "user.email=a@example.com")
            return subprocess.check_output(["git", *nomes, *args], cwd=repo, text=True).strip()

        def preparo(pasta, dono):
            arquivo = pasta / "scripts/fabrica/selar.py"
            arquivo.parent.mkdir(parents=True, exist_ok=True)
            arquivo.write_text(f"import sys\nprint('{dono}', sys.argv[1])\n")

        git("init", "-q")
        git("commit", "-qm", "vazio", "--allow-empty")
        base = git("rev-parse", "HEAD")
        preparo(repo, "head")
        git("add", "-A")
        git("commit", "-qm", "head")
        cabeca = git("rev-parse", "HEAD")
        if fluxo == "review":
            git("checkout", "-q", base)
        if base_tem:
            preparo(repo if fluxo == "review" else temporario / "fabrica", "base")

        texto = (FLUXOS / f"agent-{fluxo}.yml").read_text(encoding="utf-8")
        passo = texto.split("the agent cannot change")[1].split("\n\n")[0]
        comando = dedent(passo.split("run: |\n")[1])
        ambiente = {**os.environ, "RUNNER_TEMP": str(temporario), "HEAD_SHA": cabeca, "BASE_REF": "main"}
        return subprocess.check_output(["bash", "-euc", comando], cwd=repo, env=ambiente, text=True).strip()

    def test_base_com_o_preparo_nunca_usa_o_do_head(self):
        self.assertEqual("base HEAD", self.rodar("review", True))
        self.assertEqual("base origin/main", self.rodar("implement-pr", True))

    def test_base_sem_o_preparo_usa_o_do_head(self):
        self.assertEqual("head HEAD", self.rodar("review", False))
        self.assertEqual("head origin/main", self.rodar("implement-pr", False))


if __name__ == "__main__":
    unittest.main()
