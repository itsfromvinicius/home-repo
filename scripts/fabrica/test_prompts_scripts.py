import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]


class EscritaEmScripts(unittest.TestCase):
    def test_quem_corrige_sabe_gravar_em_scripts(self):
        for fluxo in ("implement", "implement-pr", "review"):
            with self.subTest(fluxo):
                caminho = RAIZ / f".sandcastle/agent-workflows/{fluxo}/prompt.md"
                prompt = " ".join(caminho.read_text(encoding="utf-8").split())
                self.assertIn("the shell cannot write under `scripts/`", prompt)
                self.assertIn("change those files with the Edit and Write tools", prompt)
                self.assertIn("`git rm --cached`", prompt)


if __name__ == "__main__":
    unittest.main()
