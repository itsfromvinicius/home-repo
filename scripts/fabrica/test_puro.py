import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.fabrica import puro

QUEM = {
    f"GIT_{papel}_{campo}": "teste@exemplo.invalid" for papel in ("AUTHOR", "COMMITTER") for campo in ("NAME", "EMAIL")
}


class MergePuro(unittest.TestCase):
    def setUp(self):
        self.pasta = self.enterContext(tempfile.TemporaryDirectory())
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.pasta)
        self.git("init", "-q")
        self.git("remote", "add", "origin", self.pasta)
        inicio = self.commit({"a": "1"})
        self.ramo, self.base = self.commit({"a": "1", "b": "2"}, inicio), self.commit({"a": "1", "c": "3"}, inicio)
        self.juntos = {"a": "1", "b": "2", "c": "3"}

    def git(self, *args, entrada=None):
        ambiente = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")}, **QUEM}
        feito = subprocess.run(["git", *args], input=entrada, env=ambiente, capture_output=True, text=True, check=True)
        return feito.stdout.strip()

    def commit(self, arquivos, *pais):
        linhas = [
            f"100644 blob {self.git('hash-object', '-w', '--stdin', entrada=texto)}\t{nome}"
            for nome, texto in arquivos.items()
        ]
        arvore = self.git("mktree", entrada="\n".join(linhas) + "\n")
        return self.git("commit-tree", arvore, *(x for pai in pais for x in ("-p", pai)), "-m", "x")

    def puro(self, head, anterior, base, numero=7):
        self.git("update-ref", "refs/pull/7/head", head)
        return puro.merge_puro(dict(number=numero, head=dict(sha=head), base=dict(sha=base)), anterior)

    def test_ordem_dos_pais(self):
        for primeiro, segundo in ((self.ramo, self.base), (self.base, self.ramo)):
            head = self.commit(self.juntos, primeiro, segundo)
            self.assertIs(True, self.puro(head, primeiro, segundo))
            self.assertIs(False, self.puro(head, segundo, primeiro))

    def test_arvore_mexida(self):
        for extra in range(12):
            head = self.commit({**self.juntos, "c": f"outra {extra}"}, self.ramo, self.base)
            self.assertIs(False, self.puro(head, self.ramo, self.base))

    def test_sem_a_referencia_da_pr(self):
        head = self.commit(self.juntos, self.ramo, self.base)
        self.assertIs(False, self.puro(head, self.ramo, self.base, numero=8))


if __name__ == "__main__":
    unittest.main()
