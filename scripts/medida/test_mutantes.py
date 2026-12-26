import unittest
from collections import Counter

from scripts.medida import mutantes


class VerdeVazio(unittest.TestCase):
    def test_nada_testado_reprova(self):
        self.assertEqual(len(mutantes.problemas(["git"], {"git": Counter({"not checked": 9})})), 2)
        self.assertEqual(len(mutantes.problemas(["git"], {})), 1)
        self.assertEqual(len(mutantes.problemas(["git"], {"git": Counter({"no tests": 3})})), 1)

    def test_resto_sem_testar_reprova(self):
        self.assertEqual(len(mutantes.problemas(["git"], {"git": Counter({"killed": 1, "not checked": 1})})), 1)

    def test_testado_passa(self):
        self.assertEqual(mutantes.problemas(["git"], {"git": Counter({"killed": 1})}), [])

    def test_as_partes_cobrem_tudo_sem_repetir(self):
        soma = [m for n in range(1, 9) for m in mutantes.da_parte(n, 8)]
        self.assertEqual(sorted(soma), sorted(mutantes.modulos()))
