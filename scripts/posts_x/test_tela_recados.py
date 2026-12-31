import shutil
import subprocess
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("node"), "precisa do node")
class Recados(unittest.TestCase):
    def test_notas_e_avisos_do_cartao(self):
        prova = Path(__file__).parent / "telas/recados.test.mjs"
        feito = subprocess.run(["node", "--test", str(prova)], capture_output=True, text=True, timeout=60)
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
