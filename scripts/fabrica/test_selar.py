import os
import runpy
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.fabrica import selar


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
        (self.raiz / "bin/sudo").write_text('#!/bin/sh\nexec "$@"\n')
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

    def test_o_programa_usa_o_ref_pedido(self):
        with mock.patch("sys.argv", ["selar.py", "nao-existe"]):
            with self.assertRaises(subprocess.CalledProcessError) as erro:
                runpy.run_path(str(Path(__file__).parent / "selar.py"), run_name="__main__")
        self.assertIn("nao-existe", erro.exception.cmd)


if __name__ == "__main__":
    unittest.main()
