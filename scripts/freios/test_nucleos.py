import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from scripts.freios import navegador, nucleos, partes

RAIZ = Path(__file__).resolve().parents[2]
CASO = """import os, socket, sys, tempfile, time, unittest
from pathlib import Path

class Caso(unittest.TestCase):
    def test_exemplo(self):
        print('saída de', __name__)
        self.assertEqual(sys.modules['__main__'].__package__, 'unittest')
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

    def rodar(self, total, *opcoes, comparar=False):
        comando = [sys.executable, "-m", "scripts.freios.nucleos", str(total), *opcoes]
        comando += ["--comparar"] if comparar else ["--registro", str(self.registro)]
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

    def test_portas_simultaneas_ficam_reservadas_pelo_sistema(self):
        for nome in ("a", "b"):
            self.modulo(
                nome,
                """with socket.socket() as servidor:
            servidor.bind(("127.0.0.1", 0))
            servidor.listen()
            Path(__name__).write_text(str(servidor.getsockname()[1]))
            for _ in range(500):
                if Path("test_a").exists() and Path("test_b").exists():
                    break
                time.sleep(0.01)
            else:
                self.fail("os dois servidores não rodaram juntos")""",
            )
        feito = self.rodar(2)
        self.assertEqual(feito.returncode, 0, feito.stderr)
        self.assertNotEqual((self.raiz / "test_a").read_text(), (self.raiz / "test_b").read_text())

    def test_comparar_reprova_pulo_novo_com_id_identico(self):
        self.modulo("a", "pass")
        self.modulo("b", 'if Path("marca").exists(): self.skipTest("novo")\n        Path("marca").touch()')
        feito = self.rodar(2, comparar=True)
        self.assertEqual(feito.returncode, 1, feito.stderr)
        self.assertIn('+    "test_b.Caso.test_exemplo"', feito.stdout)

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

    def test_nucleo_sem_modulo_nao_reprova_a_parte(self):
        self.modulo("a", "pass")
        feito = self.rodar(3)
        self.assertEqual(feito.returncode, 0, feito.stderr)
        self.assertEqual(json.loads(self.registro.read_text())["ids"], ["test_a.Caso.test_exemplo"])
        self.modulo("a", "os._exit(5)")
        self.assertEqual(self.rodar(3).returncode, 1)

    def test_teste_travado_para_no_prazo_e_mostra_onde_parou(self):
        self.modulo("preso", "sys.stdout.flush(); time.sleep(25)")
        self.modulo("solto", "pass")
        inicio = time.monotonic()
        feito = self.rodar(2, "--prazo", "4")
        self.assertLess(time.monotonic() - inicio, 20)
        self.assertEqual(feito.returncode, 1, feito.stderr)
        self.assertIn("saída de test_preso", feito.stderr)
        self.assertIn("código -9, parado no prazo", feito.stderr)
        self.assertEqual(feito.stderr.count("não terminou os testes"), 1)

    def test_processo_solto_por_um_teste_nao_segura_a_parte(self):
        self.modulo("orfao", "__import__('subprocess').Popen(['sleep', '20'])")
        self.modulo("solto", "pass")
        inicio = time.monotonic()
        feito = self.rodar(2)
        self.assertEqual(feito.returncode, 0, feito.stderr)
        self.assertLess(time.monotonic() - inicio, 15)

    def test_troca_por_repetido_nao_passa_com_mesma_contagem(self):
        for faltou, extra in [("a", "b"), ("b", "a")]:
            with self.assertRaises(ValueError) as erro:
                nucleos.conferir(
                    [{"esperados": ["a", "b"], "ids": [extra], "pulos": []}, {"ids": [extra], "pulos": []}]
                )
            self.assertEqual(
                str(erro.exception), f"Testes ausentes: Counter({{'{faltou}': 1}}); extras: Counter({{'{extra}': 1}})"
            )

    def test_sozinho_nao_se_mistura_nem_se_repete(self):
        nomes = [*partes.SOZINHOS, "leve", "pesado"]
        grupos = []
        for nome in nomes:
            caso = type("Caso", (unittest.TestCase,), {"__module__": nome})
            grupos.append(partes.Cronometrada(nome, [caso()]))
        suite = partes.Parte(grupos, {"leve": 1, "pesado": 10})
        fatias = [[grupo.nome for grupo in partes.por_nucleo(suite, i, 2)[0]] for i in (-1, 0, 1)]
        self.assertEqual(fatias, [list(partes.SOZINHOS), ["pesado"], ["leve"]])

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
