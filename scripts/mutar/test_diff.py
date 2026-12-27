import unittest

from scripts.mutar import diff
from scripts.mutar.apoio_de_teste_mutar import Repo

TRECHOS = """diff --git a/a.py b/a.py
--- a/a.py
+++ b/a.py
@@ -1 +1 @@
-x
+y
@@ -5,0 +7,2 @@
+++ b/nao_e_arquivo.py
+z
@@ -20,3 +23,0 @@
-apagada
diff --git a/b c.py b/b c.py
+++ b/b c.py\t
@@ -0,0 +1,3 @@
"""


class Trechos(unittest.TestCase):
    def test_soma_os_trechos_e_ignora_o_que_so_apagou(self):
        self.assertEqual(diff.ler_trechos(TRECHOS), {"a.py": {1, 7, 8}, "b c.py": {1, 2, 3}})

    def test_junta_linhas_seguidas(self):
        self.assertEqual(diff.intervalos({9, 1, 2, 3, 7}), [(1, 3), (7, 7), (9, 9)])

    def test_reconhece_teste(self):
        for caminho in ("a/test_x.py", "x.test.ts", "x.spec.js", "apoio_de_teste.py", "conftest.py"):
            self.assertTrue(diff.eh_teste(caminho), caminho)
        self.assertFalse(diff.eh_teste("testes/contador.py"))


class LinhasMudadas(Repo):
    def test_commit_da_branch_sem_commit_e_arquivo_novo(self):
        self.commitar(a="um = 1\ndois = 2\n", velho="a = 1\nb = 2\nc = 3\nd = 4\n")
        self.git("checkout", "-q", "-b", "outra")
        self.commitar(a="um = 1\ndois = 22\n")
        self.git("mv", "velho.py", "renomeado.py")
        self.escrever("renomeado.py", "a = 1\nb = 2\nc = 33\nd = 4\n")
        self.escrever("a.py", "um = 11\ndois = 22\n")
        self.escrever("novo.py", "n = 1\nm = 2\n")
        esperado = {"a.py": {1, 2}, "renomeado.py": {3}, "novo.py": {1, 2}}
        self.assertEqual(diff.linhas_mudadas(self.raiz, diff.base_comum(self.raiz, "main")), esperado)

    def test_o_que_a_main_andou_nao_conta(self):
        self.commitar(a="um = 1\n", b="dois = 2\n")
        self.git("checkout", "-q", "-b", "outra")
        self.git("checkout", "-q", "main")
        self.commitar(b="dois = 3\n")
        self.git("checkout", "-q", "outra")
        self.assertEqual(diff.linhas_mudadas(self.raiz, diff.base_comum(self.raiz, "main")), {})


if __name__ == "__main__":
    unittest.main()
