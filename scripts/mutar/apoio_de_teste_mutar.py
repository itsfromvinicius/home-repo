import shutil
import tempfile
import unittest
from pathlib import Path

from scripts.mutar import diff

QUEM = ("-c", "user.name=t", "-c", "user.email=t@localhost", "-c", "core.hooksPath=/dev/null")


class Repo(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp(prefix="mutar-teste-"))
        self.addCleanup(shutil.rmtree, self.pasta, ignore_errors=True)
        self.raiz = self.pasta / "repo"
        self.raiz.mkdir()
        self.git("init", "-q", "-b", "main")

    def git(self, *args):
        return diff.git(self.raiz, *args)

    def escrever(self, caminho, texto):
        alvo = self.raiz / caminho
        alvo.parent.mkdir(parents=True, exist_ok=True)
        alvo.write_text(texto, encoding="utf-8")

    def commitar(self, **arquivos):
        for caminho, texto in arquivos.items():
            self.escrever(caminho.replace("__", "/") + ".py", texto)
        self.git("add", "-A")
        self.git(*QUEM, "commit", "-q", "--allow-empty", "-m", "c")
