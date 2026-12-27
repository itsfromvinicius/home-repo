import subprocess
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]


class OFilhoAbre(unittest.TestCase):
    def test_processo_filho_le_arquivo_da_lista(self):
        subprocess.run(["sh", "-c", "cat docs/decisoes.md >/dev/null"], cwd=RAIZ, check=True)
