import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.fabrica import falha

RECUSA = "the response contains terminal escape sequences; pass --allow-escape-sequences to output it anyway"
GH = f"""#!/bin/sh
case "$*" in
  *--allow-escape-sequences*) cat "$LOG";;
  *) echo '{RECUSA}' >&2; exit 1;;
esac
"""


class LogComCor(unittest.TestCase):
    def ler(self, log):
        with tempfile.TemporaryDirectory() as pasta:
            (Path(pasta) / "gh").write_text(GH, encoding="utf-8")
            (Path(pasta) / "gh").chmod(0o755)
            (Path(pasta) / "log").write_text(log, encoding="utf-8")
            muda = {"PATH": f"{pasta}:{os.environ['PATH']}", "LOG": f"{pasta}/log"}
            with mock.patch.dict(os.environ, muda):
                return falha.fim_do_log("a/b", {"id": 7})

    def test_log_com_cor_e_lido_e_chega_sem_cor(self):
        log = self.ler("2026-12-26T23:35:00.1Z \x1b[36;1m\x1b[0m\x1b[31mFAIL: test_x\x1b[0m\n##[error]saiu 1\n")
        self.assertEqual(log, "FAIL: test_x\n##[error]saiu 1\n")

    def test_freio_com_cor_ainda_e_reconhecido(self):
        log = self.ler("2026-12-26T23:35:00.1Z \x1b[31m✗ autoria: um commit\x1b[0m\n")
        self.assertEqual(
            falha.classe({"conclusion": "failure", "steps": [{"name": "Freios", "conclusion": "failure"}]}, log),
            falha.FILA,
        )


if __name__ == "__main__":
    unittest.main()
