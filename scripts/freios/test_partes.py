import io
import os
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from scripts.freios import partes
from scripts.freios.contexto import carregar_json

RAIZ = Path(__file__).resolve().parents[2]
QUANTAS = 5


def ids(testes):
    return Counter(teste.id() for teste in testes)


class ASomaDasPartes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        carregador = unittest.TestLoader()
        cls.todos = list(partes.achatar(carregador.discover(str(RAIZ))))
        cls.medidas = carregar_json("tempos.json")
        cls.fatias = [partes.da_parte(cls.todos, cls.medidas, n, QUANTAS) for n in range(1, QUANTAS + 1)]

    def test_a_soma_roda_exatamente_os_testes_do_discover_sem_faltar_nem_repetir(self):
        self.assertGreater(len(self.todos), 1000)
        self.assertEqual(sum((ids(f) for f in self.fatias), Counter()), ids(self.todos))

    def test_um_modulo_nunca_se_divide_entre_duas_partes(self):
        modulos = [{partes.modulo(t) for t in f} for f in self.fatias]
        self.assertEqual(sum(map(len, modulos)), len(set().union(*modulos)))

    def test_cada_parte_mantem_a_ordem_do_discover(self):
        posicao = {id(t): i for i, t in enumerate(self.todos)}
        for fatia in self.fatias:
            ordem = [posicao[id(t)] for t in fatia]
            self.assertEqual(ordem, sorted(ordem))

    def test_nenhuma_parte_passa_de_um_terco_do_tempo(self):
        pesos = partes.pesos(self.todos, self.medidas)
        for fatia in self.fatias:
            self.assertLess(sum(pesos[m] for m in {partes.modulo(t) for t in fatia}), sum(pesos.values()) / 3)


class PulosDeVideo(unittest.TestCase):
    def rodar(self, motivo, nome="scripts.video.test_exemplo", exigir="1"):
        class Exemplo(unittest.TestCase):
            def runTest(self):
                self.skipTest(motivo)

        with patch.dict(os.environ, EXIGIR_FFMPEG=exigir):
            return partes.Cronometrada(nome, [Exemplo()]).run(unittest.TestResult())

    def test_pulo_de_ffmpeg_ou_ffprobe_reprova_a_parte_e_mostra_o_motivo(self):
        for motivo in ("sem ffmpeg", "precisa de FFprobe"):
            resultado = self.rodar(motivo)
            self.assertFalse(resultado.wasSuccessful())
            self.assertIn(motivo, resultado.failures[0][1])

    def test_nao_reprova_outros_pulos_nem_a_rodada_local(self):
        self.assertTrue(self.rodar("Chromium indisponível").wasSuccessful())
        self.assertTrue(self.rodar("sem ffmpeg", nome="scripts.test_outro").wasSuccessful())
        for valor in ("0", "2"):
            self.assertTrue(self.rodar("sem ffmpeg", exigir=valor).wasSuccessful())


class OAvisoDeMedidaVelha(unittest.TestCase):
    def rodar(self, duracoes, medidos=()):
        casos = [
            type("Caso", (unittest.TestCase,), {"__module__": nome, "runTest": lambda _: None}) for nome in duracoes
        ]
        relogio = [instante for segundos in duracoes.values() for instante in (0.0, segundos)]
        saida = io.StringIO()
        with (
            patch.dict(os.environ, PARTE="1/1"),
            patch.object(unittest.TestLoader, "discover", return_value=[caso() for caso in casos]),
            patch.object(partes, "carregar_json", return_value={"modulos": dict.fromkeys(medidos, 1.0)}),
        ):
            suite = partes.load_tests(None, None, None)
            with patch.object(partes.time, "monotonic", side_effect=relogio), patch.object(sys, "stderr", saida):
                self.assertTrue(suite.run(unittest.TestResult()).wasSuccessful())
        return saida.getvalue()

    def test_avisa_com_o_conserto_quando_a_soma_sem_medida_passa_do_limite(self):
        saida = self.rodar({"test_a": 6.0, "test_b": 4.5})
        self.assertIn("::warning title=", saida)
        self.assertIn("2 módulo(s) sem medida somam 10.5 s", saida)
        self.assertIn("--log | python -m scripts.freios.partes", saida)

    def test_cala_quando_esta_em_dia(self):
        self.assertNotIn("::warning", self.rodar({"test_a": 60.0}, medidos=["test_a"]))
        self.assertNotIn("::warning", self.rodar({"test_a": 6.0, "test_b": 4.0}))

    def test_os_pesos_do_repo_cobrem_modulos_pesados_que_estavam_sem_medida(self):
        pesados = {
            "scripts.fabrica.test_ordens": 37.18,
            "scripts.mutar.test_vizinhos": 33.32,
            "scripts.test_crew_decisoes_troca": 16.15,
        }
        self.assertIsNone(partes.aviso_de_medida(pesados, carregar_json("tempos.json")["modulos"]))

    def test_modulo_no_corte_conta_porque_sera_gravado(self):
        self.assertIn("::warning title=", self.rodar({f"test_{n}": 0.5 for n in range(21)}))

    def test_modulo_abaixo_do_corte_nao_conta_porque_nunca_e_gravado(self):
        self.assertNotIn("::warning", self.rodar({f"test_{n}": 0.49 for n in range(30)}))

    def test_modulo_que_nao_rodou_nao_conta(self):
        resultado = unittest.TestResult()
        resultado.stop()
        modulos = [partes.Cronometrada(f"test_{n}", []) for n in range(30)]
        saida = io.StringIO()
        with patch.object(sys, "stderr", saida):
            partes.Parte(modulos, {}).run(resultado)
        self.assertEqual(saida.getvalue(), "")


class OComando(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name)

    def modulo(self, nome, corpo):
        (self.pasta / f"test_{nome}.py").write_text(
            f"import unittest\nclass T(unittest.TestCase):\n    def test_{nome}(self):\n        {corpo}\n",
            encoding="utf-8",
        )

    def rodar(self, parte):
        ambiente = {**os.environ, "PARTE": parte, "PYTHONPATH": str(RAIZ)}
        return subprocess.run(
            [sys.executable, "-m", "unittest", "scripts.freios.partes"],
            cwd=self.pasta,
            env=ambiente,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )

    def codigos(self):
        return [int(self.rodar(f"{n}/2").returncode != 0) for n in (1, 2)]

    def test_passa_quando_tudo_passa(self):
        self.modulo("a", "pass")
        self.modulo("b", "pass")
        self.assertEqual(self.codigos(), [0, 0])
        registro = "".join(self.rodar(f"{n}/2").stderr for n in (1, 2))
        novas = partes.regravar(registro, {"medido_em": "x", "modulos": {"test_a": 9.0, "test_z": 1.0}})
        self.assertEqual(novas["modulos"], {"test_z": 1.0})
        self.assertEqual(
            partes.regravar("..tempo-de-modulo test_a 3.50", novas)["modulos"], {"test_a": 3.5, "test_z": 1.0}
        )
        with self.assertRaises(ValueError):
            partes.regravar("Ran 2 tests", novas)

    def test_so_separa_o_robo_se_houver_job_proprio(self):
        nomes = ["scripts.robo_facebook.test_a", "scripts.robo_facebook_vizinho.test_a", "test_a"]
        casos = [type("Caso", (unittest.TestCase,), {"__module__": nome})() for nome in nomes]
        for valor in ("", "0", "1"):
            with (
                patch.dict(os.environ, ROBO_EM_JOB_PROPRIO=valor, PARTE="1/1"),
                patch.object(unittest.TestLoader, "discover", return_value=casos),
            ):
                encontrados = list(partes.achatar(partes.load_tests(None, None, None)))
                self.assertEqual(encontrados, casos[1:] if valor == "1" else casos)

    def test_so_a_parte_do_teste_quebrado_falha(self):
        self.modulo("a", "pass")
        self.modulo("b", "self.fail()")
        self.assertEqual(sorted(self.codigos()), [0, 1])

    def test_modulo_que_nao_carrega_derruba_todas_as_partes(self):
        self.modulo("a", "pass")
        self.modulo("b", "pass")
        (self.pasta / "test_c.py").write_text("import nao_existe\n", encoding="utf-8")
        for parte in ("1/2", "2/2"):
            resposta = self.rodar(parte)
            self.assertNotEqual(resposta.returncode, 0)
            self.assertIn("módulo(s) de teste não carregaram", resposta.stderr)
            self.assertIn("No module named 'nao_existe'", resposta.stderr)

    def test_parte_vazia_nao_passa(self):
        self.modulo("a", "pass")
        self.assertEqual(self.codigos(), [0, 1])

    def test_parte_mal_escrita_nao_passa(self):
        self.modulo("a", "pass")
        for parte in ("", "0/4", "5/4", "x/4", "4"):
            with self.subTest(parte=parte):
                resposta = self.rodar(parte)
                self.assertNotEqual(resposta.returncode, 0)
                self.assertIn("use qual/quantas", resposta.stderr)

    def test_quem_roda_e_o_unittest_como_no_discover(self):
        self.modulo("a", "import sys; self.assertEqual(sys.modules['__main__'].__package__, 'unittest')")
        self.assertEqual(self.rodar("1/1").returncode, 0)


if __name__ == "__main__":
    unittest.main()
