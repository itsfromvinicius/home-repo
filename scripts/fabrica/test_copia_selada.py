import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.fabrica import selar


class CopiaSelada(unittest.TestCase):
    def test_modulos_da_entrega_abrem_so_com_a_copia_selada(self):
        rodar = subprocess.run

        def sem_sudo(args, **opcoes):
            return rodar(args[1:] if args[0] == "sudo" else args, **opcoes)

        falhas = {}
        with tempfile.TemporaryDirectory() as pasta:
            copia = Path(pasta) / "base"
            with (
                patch.object(selar.subprocess, "run", side_effect=sem_sudo),
                patch.object(selar, "alteravel", return_value=None),
            ):
                selar.selar("HEAD", copia)
            for modulo in ("entrega", "pesquisa"):
                feito = rodar(
                    [sys.executable, "-P", "-c", f"import scripts.fabrica.{modulo}"],
                    cwd=pasta,
                    env={**os.environ, "PYTHONPATH": str(copia)},
                    capture_output=True,
                    text=True,
                )
                if feito.returncode:
                    falhas[modulo] = feito.stderr.splitlines()[-1]
        self.assertEqual(falhas, {})
