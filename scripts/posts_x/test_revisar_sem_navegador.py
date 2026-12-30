import shutil
import subprocess
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("node"), "precisa do node")
class RevisarSemNavegador(unittest.TestCase):
    def test_pedido_de_aprovacao_e_novo_toque_apos_recusa(self):
        prova = Path(__file__).with_name("revisar.test.cjs")
        feito = subprocess.run(["node", "--test", str(prova)], capture_output=True, text=True, timeout=60)
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)
