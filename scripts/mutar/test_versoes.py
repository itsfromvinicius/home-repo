import re
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
ARQUIVOS = ("requirements-montagem.txt", "requirements.txt")
FLUXOS = (
    ".github/workflows/agent-implement.yml",
    ".github/workflows/agent-implement-pr.yml",
    "scripts/mutar/remoto.yml",
)


class VersoesDaMedicao(unittest.TestCase):
    def test_cada_dependencia_tem_versao_e_hash(self):
        for arquivo in ARQUIVOS:
            linhas = (RAIZ / "scripts/mutar" / arquivo).read_text(encoding="utf-8").splitlines()
            self.assertTrue(linhas)
            for linha in linhas:
                with self.subTest(linha=linha):
                    self.assertRegex(linha, r"^[\w.-]+==[\w.]+ --hash=sha256:[0-9a-f]{64}$")

    def test_quem_instala_confere_o_hash_e_fixa_a_montagem_antes(self):
        for fluxo in FLUXOS:
            with self.subTest(fluxo=fluxo):
                texto = (RAIZ / fluxo).read_text(encoding="utf-8")
                chamadas = [linha for linha in texto.splitlines() if re.search(r"mutar/requirements", linha)]
                self.assertEqual(2, len(chamadas))
                for linha, arquivo in zip(chamadas, ARQUIVOS):
                    self.assertIn("--require-hashes", linha)
                    self.assertIn(f"scripts/mutar/{arquivo}", linha)
                self.assertIn("--no-build-isolation", chamadas[1])


if __name__ == "__main__":
    unittest.main()
