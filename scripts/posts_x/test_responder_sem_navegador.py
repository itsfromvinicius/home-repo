import shutil
import subprocess
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("node"), "precisa do node")
class ResponderSemNavegador(unittest.TestCase):
    def test_fila_e_idades_no_modulo_servido(self):
        prova = Path(__file__).with_name("telas") / "responder.test.cjs"
        feito = subprocess.run(["node", "--test", str(prova)], capture_output=True, text=True, timeout=60)
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
