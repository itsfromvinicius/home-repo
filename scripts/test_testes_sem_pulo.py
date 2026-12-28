import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PASSA = "def test_a(self):\n        pass"
FALHA = "def test_a(self):\n        self.fail('quebrou')"
PULA = "def test_a(self):\n        self.skipTest('sem Chromium')"


class SemPulo(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.raiz = Path(pasta.name)

    def pacote(self, nome, corpo=None, enfeite=""):
        pasta = self.raiz / nome
        pasta.mkdir()
        (pasta / "__init__.py").write_text("")
        if corpo:
            texto = f"import unittest\n\n\n{enfeite}class T(unittest.TestCase):\n    {corpo}\n"
            (pasta / f"test_{nome}.py").write_text(texto)

    def rodar(self, *pastas):
        return subprocess.run(
            [sys.executable, "-m", "scripts.testes_sem_pulo", *pastas],
            cwd=self.raiz,
            env=os.environ | {"PYTHONPATH": str(REPO)},
            capture_output=True,
            text=True,
        )

    def test_tudo_passando_aprova(self):
        self.pacote("verde", PASSA)
        feito = self.rodar("verde")
        self.assertEqual(feito.returncode, 0, feito.stderr)
        self.assertNotIn("REPROVADO", feito.stderr)

    def test_pulo_reprova_e_diz_qual_e_por_que(self):
        self.pacote("pulo", PULA)
        feito = self.rodar("pulo")
        self.assertEqual(feito.returncode, 1, feito.stderr)
        self.assertIn("REPROVADO pulo: teste pulado: pulo.test_pulo.T.test_a: sem Chromium", feito.stderr)

    def test_classe_inteira_pulada_reprova_pelo_motivo_do_pulo(self):
        self.pacote("classe", PASSA, "@unittest.skip('sem tela')\n")
        feito = self.rodar("classe")
        self.assertEqual(feito.returncode, 1, feito.stderr)
        self.assertIn("sem tela", feito.stderr)
        self.assertNotIn("nenhum teste", feito.stderr)

    def test_modulo_inteiro_pulado_reprova_pelo_motivo_do_pulo(self):
        self.pacote("modulo", PASSA, "def setUpModule():\n    raise unittest.SkipTest('sem ffmpeg')\n\n\n")
        feito = self.rodar("modulo")
        self.assertEqual(feito.returncode, 1, feito.stderr)
        self.assertRegex(feito.stderr, "REPROVADO modulo: teste pulado: .*: sem ffmpeg")
        self.assertNotIn("nenhum teste", feito.stderr)

    def test_falha_reprova(self):
        self.pacote("vermelho", FALHA)
        feito = self.rodar("vermelho")
        self.assertEqual(feito.returncode, 1, feito.stderr)
        self.assertIn("REPROVADO vermelho: há teste que falhou", feito.stderr)

    def test_falha_nao_esconde_o_pulo_da_mesma_pasta(self):
        self.pacote("misto", f"{FALHA}\n\n    {PULA.replace('test_a', 'test_b')}")
        feito = self.rodar("misto")
        self.assertEqual(feito.returncode, 1, feito.stderr)
        self.assertIn("REPROVADO misto: há teste que falhou", feito.stderr)
        self.assertIn("REPROVADO misto: teste pulado: misto.test_misto.T.test_b: sem Chromium", feito.stderr)

    def test_pasta_sem_teste_reprova(self):
        self.pacote("vazio")
        feito = self.rodar("vazio")
        self.assertEqual(feito.returncode, 1, feito.stderr)
        self.assertIn("REPROVADO vazio: nenhum teste encontrado", feito.stderr)

    def test_pulo_na_primeira_pasta_nao_some_com_a_segunda_verde(self):
        self.pacote("um", PULA)
        self.pacote("dois", PASSA)
        feito = self.rodar("um", "dois")
        self.assertEqual(feito.returncode, 1, feito.stderr)
        self.assertIn("REPROVADO um:", feito.stderr)
        self.assertNotIn("REPROVADO dois:", feito.stderr)

    def test_pulo_na_segunda_pasta_reprova(self):
        self.pacote("um", PASSA)
        self.pacote("dois", PULA)
        feito = self.rodar("um", "dois")
        self.assertEqual(feito.returncode, 1, feito.stderr)
        self.assertIn("REPROVADO dois:", feito.stderr)

    def test_sem_pasta_mostra_o_uso(self):
        feito = self.rodar()
        self.assertEqual(feito.returncode, 2, feito.stderr)
        self.assertIn("uso:", feito.stderr)


if __name__ == "__main__":
    unittest.main()
