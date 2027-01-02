import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
CASO = """import os, unittest
from pathlib import Path

class Caso(unittest.TestCase):
    def test_caso(self):
        Path(__name__ + ".pid").write_text(str(os.getpid()))
        ACAO
"""


class ComandoDoCi(unittest.TestCase):
    def test_usa_dois_processos_e_reprova_a_falha(self):
        fluxo = (RAIZ / ".github/workflows/freios.yml").read_text(encoding="utf-8")
        comando = re.search(r"PARTE: .*\n        run: (python .*)", fluxo)[1]
        with tempfile.TemporaryDirectory() as pasta:
            raiz = Path(pasta)
            for nome, acao in (("bom", "pass"), ("ruim", "self.fail('defeito')")):
                (raiz / f"test_{nome}.py").write_text(CASO.replace("ACAO", acao), encoding="utf-8")
            feito = subprocess.run(
                ["bash", "-c", f'nproc() {{ echo 2; }}\npython() {{ "{sys.executable}" "$@"; }}\n{comando}'],
                cwd=raiz,
                env=dict(os.environ, PYTHONPATH=str(RAIZ), PARTE="1/1"),
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            )
            donos = {arquivo.read_text(encoding="utf-8") for arquivo in raiz.glob("*.pid")}
        self.assertEqual(len(donos), 2, feito.stderr)
        self.assertNotEqual(feito.returncode, 0)
        self.assertIn("FAIL: test_caso (test_ruim.Caso.test_caso)", feito.stderr)
        self.assertIn("AssertionError: defeito", feito.stderr)
