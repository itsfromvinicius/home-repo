import os
import re
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

FLUXO = Path(__file__).resolve().parents[2] / ".github/workflows/freios.yml"
PASSO = re.compile(
    r"- name: Tipos e testes dos scripts da fábrica\n(?:        .*\n)*?        run: \|\n((?:          .*\n)+)"
)
PACOTE = ".sandcastle/package.json"
NPM = """#!/bin/sh
echo "npm $*"
test -f .sandcastle/package.json
"""
TRES = ["npm ci", "npm run typecheck", "npm test"]


class PassoDaFabrica(unittest.TestCase):
    def setUp(self):
        temporaria = tempfile.TemporaryDirectory()
        self.addCleanup(temporaria.cleanup)
        self.repo = Path(temporaria.name) / "repo"
        self.repo.mkdir()
        ferramentas = Path(temporaria.name) / "bin"
        ferramentas.mkdir()
        (ferramentas / "npm").write_text(NPM, encoding="utf-8")
        (ferramentas / "npm").chmod(0o755)
        self.ambiente = {**os.environ, "PATH": f"{ferramentas}:{os.environ['PATH']}"}
        self.git("init", "-q", "-b", "main")
        self.antigo = self.commit("leia.md")
        self.novo = self.commit(PACOTE)
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")

    def git(self, *args):
        quem = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.hooksPath=/dev/null"]
        return subprocess.run(
            ["git", *quem, *args], cwd=self.repo, check=True, capture_output=True, text=True
        ).stdout.strip()

    def commit(self, caminho):
        (self.repo / caminho).parent.mkdir(exist_ok=True)
        (self.repo / caminho).write_text("{}\n", encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-qm", caminho)
        return self.git("rev-parse", "HEAD")

    def rodar(self, base="main"):
        comando = textwrap.dedent(PASSO.search(FLUXO.read_text(encoding="utf-8"))[1])
        feito = subprocess.run(
            ["bash", "-e", "-c", comando],
            cwd=self.repo,
            env={**self.ambiente, "BASE": base},
            capture_output=True,
            text=True,
            check=False,
        )
        rodou = [" ".join(linha.split()[: 3 if " run " in linha else 2]) for linha in feito.stdout.splitlines()]
        return feito.returncode, [linha for linha in rodou if linha.startswith("npm")], feito.stdout

    def test_pr_antiga_sem_a_pasta_e_dispensada_e_diz_por_que(self):
        self.git("checkout", "-q", self.antigo)
        self.commit("outro.md")
        codigo, rodou, fala = self.rodar()
        self.assertEqual((codigo, rodou), (0, []))
        self.assertIn(f"dispensado: {PACOTE} não existe nesta PR nem em {self.antigo}", fala)

    def test_pr_que_apaga_a_pasta_reprova(self):
        self.git("rm", "-q", PACOTE)
        self.commit("outro.md")
        codigo, rodou, _ = self.rodar()
        self.assertNotEqual(codigo, 0)
        self.assertEqual(rodou, ["npm ci"])

    def test_pr_com_a_pasta_roda_tudo(self):
        self.commit("outro.md")
        self.assertEqual(self.rodar()[:2], (0, TRES))

    def test_pr_antiga_que_ja_traz_a_pasta_roda_tudo(self):
        self.git("checkout", "-q", self.antigo)
        self.commit(PACOTE)
        self.assertEqual(self.rodar()[:2], (0, TRES))

    def test_sem_a_base_nada_e_dispensado(self):
        self.git("checkout", "-q", self.antigo)
        self.commit("outro.md")
        for base in ("", "nao-existe"):
            with self.subTest(base=base):
                self.assertNotEqual(self.rodar(base)[0], 0)


if __name__ == "__main__":
    unittest.main()
