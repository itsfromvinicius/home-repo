import os
import re
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
PASSOS = {
    "implement": "Check the agent committed",
    "implement-pr": "Pack the commits, the text and the screenshots",
    "review": "Pack the commits, the text and the screenshots",
}
VELHO = "scripts/velho.py"


def comando_do_passo(fluxo):
    texto = (RAIZ / f".github/workflows/agent-{fluxo}.yml").read_text(encoding="utf-8")
    padrao = rf"- name: {PASSOS[fluxo]}\n(?:        .*\n|          .*\n)*?        run: \|\n((?:          .*\n)+)"
    return textwrap.dedent(re.search(padrao, texto)[1])


class SobrasDoAgente(unittest.TestCase):
    def setUp(self):
        temporaria = tempfile.TemporaryDirectory()
        self.addCleanup(temporaria.cleanup)
        self.temp = Path(temporaria.name)
        self.repo = self.temp / "repo"
        for pasta in ("fabrica", "freios"):
            shutil.copytree(
                RAIZ / "scripts" / pasta,
                self.repo / "scripts" / pasta,
                ignore=shutil.ignore_patterns("__pycache__", "node_modules"),
            )
        shutil.copy(RAIZ / "scripts/__init__.py", self.repo / "scripts")
        shutil.copytree(self.repo / "scripts", self.temp / "fabrica/scripts")
        (self.repo / ".gitignore").write_text("__pycache__/\n", encoding="utf-8")
        self.escrever(VELHO, "velho\n")
        self.git("init", "-q")
        self.commit()
        self.base = self.git("rev-parse", "HEAD").strip()

    def git(self, *args):
        comando = ["git", "-c", "user.name=a", "-c", "user.email=a@b.invalid", "-c", "core.hooksPath=/dev/null", *args]
        return subprocess.run(comando, cwd=self.repo, check=True, capture_output=True, text=True).stdout

    def escrever(self, nome, texto):
        (self.repo / nome).write_text(texto, encoding="utf-8")

    def commit(self):
        self.git("add", "-A", "--", ".", f":!{VELHO}" if hasattr(self, "base") else ".")
        self.git("commit", "-qm", "x")

    def apagar(self):
        self.git("rm", "-q", "--cached", VELHO)
        self.git("commit", "-qm", "apaga")

    def rodar(self, fluxo):
        shutil.rmtree(self.temp / "delivery", ignore_errors=True)
        ambiente = {
            **os.environ,
            "BASE": self.base,
            "HEAD_SHA": self.base,
            "GITHUB_SHA": self.base,
            "GITHUB_WORKSPACE": str(RAIZ),
            "RUNNER_TEMP": str(self.temp),
            "GITHUB_OUTPUT": "/dev/null",
        }
        return subprocess.run(
            ["bash", "-c", comando_do_passo(fluxo)], cwd=self.repo, env=ambiente, capture_output=True, text=True
        )

    def passa(self, fluxo):
        feito = self.rodar(fluxo)
        self.assertEqual(0, feito.returncode, feito.stdout + feito.stderr)
        self.assertNotIn("uncommitted changes", feito.stdout)
        self.assertFalse((self.repo / VELHO).exists())

    def reprova(self, fluxo):
        feito = self.rodar(fluxo)
        self.assertIn("uncommitted changes", feito.stdout, feito.stderr)
        self.assertEqual(0 if fluxo == "implement-pr" else 1, feito.returncode, feito.stderr)

    def test_apagar_pelo_indice_passa(self):
        self.apagar()
        for fluxo in PASSOS:
            with self.subTest(fluxo):
                self.escrever(VELHO, "velho\n")
                self.passa(fluxo)

    def test_renomear_pelo_indice_passa(self):
        self.escrever("scripts/novo.py", "velho\n")
        self.git("rm", "-q", "--cached", VELHO)
        self.commit()
        for fluxo in PASSOS:
            with self.subTest(fluxo):
                self.escrever(VELHO, "velho\n")
                self.passa(fluxo)
                self.assertTrue((self.repo / "scripts/novo.py").exists())

    def test_arquivo_solto_novo_reprova(self):
        self.apagar()
        self.escrever("scripts/solto.py", "velho\n")
        for fluxo in PASSOS:
            with self.subTest(fluxo):
                self.reprova(fluxo)
                self.assertTrue((self.repo / "scripts/solto.py").exists())

    def test_sobra_alterada_reprova(self):
        self.apagar()
        self.escrever(VELHO, "mudado\n")
        for fluxo in PASSOS:
            with self.subTest(fluxo):
                self.reprova(fluxo)
                self.assertEqual("mudado\n", (self.repo / VELHO).read_text(encoding="utf-8"))

    def test_sobra_trocada_por_link_nao_e_seguida(self):
        self.apagar()
        alvo = self.temp / "alvo"
        alvo.write_text("velho\n", encoding="utf-8")
        (self.repo / VELHO).unlink()
        (self.repo / VELHO).symlink_to(alvo)
        for fluxo in PASSOS:
            with self.subTest(fluxo):
                self.reprova(fluxo)
                self.assertTrue((self.repo / VELHO).is_symlink())
                self.assertTrue(alvo.exists())


if __name__ == "__main__":
    unittest.main()
