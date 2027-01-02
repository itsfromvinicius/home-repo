import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.freios import navegador, nucleos, partes

RAIZ = Path(__file__).resolve().parents[2]
CASO = """import os, socket, tempfile, unittest
from pathlib import Path

class Caso(unittest.TestCase):
    def test_exemplo(self):
        print('saída de', __name__)
        ACAO
"""


class Processos(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.raiz = Path(pasta.name)
        self.registro = self.raiz / "registro.json"

    def modulo(self, nome, acao):
        (self.raiz / f"test_{nome}.py").write_text(CASO.replace("ACAO", acao), encoding="utf-8")

    def rodar(self, total):
        comando = [sys.executable, "-m", "scripts.freios.nucleos", str(total), "--registro", str(self.registro)]
        return subprocess.run(
            comando,
            cwd=self.raiz,
            env=dict(os.environ, PYTHONPATH=str(RAIZ), PARTE="1/1"),
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )

    def test_mesmos_ids_e_pulos_com_pastas_privadas(self):
        for nome in ("a", "b"):
            self.modulo(nome, 'Path(__name__).write_text(str(Path.home()) + "\\n" + tempfile.gettempdir())')
        self.modulo("c", 'self.skipTest("sem recurso")')
        serial = self.rodar(1)
        self.assertEqual(serial.returncode, 0, serial.stderr)
        antes = json.loads(self.registro.read_text())
        self.assertEqual(antes["pulos"], ["test_c.Caso.test_exemplo"])
        self.assertEqual(len(antes["ids"]), 3)
        self.registro.unlink()
        paralelo = self.rodar(2)
        self.assertEqual(paralelo.returncode, 0, paralelo.stderr)
        self.assertEqual(json.loads(self.registro.read_text()), antes)
        a, b = [(self.raiz / nome).read_text().splitlines() for nome in ("test_a", "test_b")]
        self.assertTrue(set(a).isdisjoint(b))

    def test_falha_morte_e_importacao_reprovam_e_preservam_saida(self):
        for acao, sinal in [
            ("self.fail('defeito')", "AssertionError: defeito"),
            ("os._exit(17)", "código 17"),
            ("os._exit(0)", "não terminou"),
        ]:
            with self.subTest(acao=acao):
                self.modulo("ruim", acao)
                feito = self.rodar(2)
                self.assertNotEqual(feito.returncode, 0)
                self.assertIn("test_exemplo", feito.stderr)
                self.assertIn("saída de test_ruim", feito.stderr)
                self.assertIn(sinal, feito.stderr)
        (self.raiz / "test_ruim.py").write_text("raise ImportError('incompleto')")
        feito = self.rodar(2)
        self.assertNotEqual(feito.returncode, 0)
        self.assertIn("test_ruim", feito.stderr)
        self.assertIn("ImportError: incompleto", feito.stderr)

    def test_troca_por_repetido_nao_passa_com_mesma_contagem(self):
        with self.assertRaisesRegex(ValueError, "ausentes.*b.*extras.*a"):
            nucleos.conferir([{"esperados": ["a", "b"], "ids": ["a", "a"], "pulos": []}])

    def test_auditoria_em_cada_nucleo_do_navegador(self):
        for indice in (0, 1):
            conferencia = navegador.conferir_o_que_abre({"scripts/crew.py"})
            suite = unittest.TestSuite([partes.Cronometrada(f"navegador {__name__}", [self]), conferencia])
            selecionados, extra = partes.por_nucleo(suite, indice, 2, navegador)
            if indice:
                self.assertEqual(list(selecionados), [])
                with self.assertRaisesRegex(AssertionError, "crew.py"):
                    extra.debug()
            else:
                self.assertIsNone(extra)
                self.assertEqual(list(partes.achatar(selecionados)), [self, conferencia])
