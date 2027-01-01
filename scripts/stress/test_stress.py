import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

from scripts.stress import relatorio

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

RAIZ = Path(__file__).resolve().parents[2]
MOTOR = os.environ.get("STRESS_MOTOR", "chromium")


def abre():
    if not sync_playwright:
        return False
    try:
        with sync_playwright() as motor:
            getattr(motor, MOTOR).launch().close()
    except Exception:
        return False
    return True


def rodar(*argumentos):
    comando = [sys.executable, "-m", "scripts.stress", *argumentos, "--motor", MOTOR]
    return subprocess.run(comando, cwd=RAIZ, capture_output=True, text=True, timeout=240, check=False)


class Veredito(unittest.TestCase):
    def test_caso_pulado_e_falta_de_prova(self):
        self.assertEqual(relatorio.veredito(rodados=3, quebrados=0, pulados=1), "FALTA PROVA")
        self.assertEqual(relatorio.veredito(rodados=0, quebrados=0, pulados=0), "FALTA PROVA")

    def test_quebra_vale_mais_que_pulo(self):
        self.assertEqual(relatorio.veredito(rodados=3, quebrados=1, pulados=1), "FALHOU")

    def test_tudo_rodado_sem_quebra_passa(self):
        self.assertEqual(relatorio.veredito(rodados=3, quebrados=0, pulados=0), "PASSOU")


class Comando(unittest.TestCase):
    def test_defeito_que_a_tela_nao_tem_como_ter_e_recusado(self):
        saida = rodar("volta", "--plantar", "clique-duplo")
        self.assertEqual(saida.returncode, 2, saida.stdout + saida.stderr)

    def test_motor_ausente_sai_como_falta_de_prova(self):
        ambiente = dict(os.environ, PLAYWRIGHT_BROWSERS_PATH=str(RAIZ / "nao-existe"))
        comando = [sys.executable, "-m", "scripts.stress", "volta", "--caso", "lista-vazia"]
        saida = subprocess.run(comando, cwd=RAIZ, env=ambiente, capture_output=True, text=True, timeout=120)
        self.assertEqual(saida.returncode, 1, saida.stdout + saida.stderr)
        self.assertIn("FALTA PROVA", saida.stdout)
        self.assertNotIn("PASSOU", saida.stdout)


@unittest.skipUnless(abre(), "o navegador do Playwright não abre aqui")
class Navegador(unittest.TestCase):
    def passa(self, *argumentos):
        saida = rodar(*argumentos)
        self.assertEqual(saida.returncode, 0, saida.stdout + saida.stderr)
        self.assertIn("PASSOU", saida.stdout)
        self.assertRegex(saida.stdout, r"Tempo: \d+ s")
        return saida.stdout

    def quebra(self, passo, *argumentos):
        saida = rodar(*argumentos)
        self.assertEqual(saida.returncode, 1, saida.stdout + saida.stderr)
        self.assertIn("FALHOU", saida.stdout)
        self.assertIn(f"passo: {passo}", saida.stdout)
        pasta = Path(re.search(r"Provas: (\S+)", saida.stdout)[1])
        self.assertTrue(list(pasta.glob("FALHOU-*.png")))

    def test_decisoes_sem_defeito_passa_nos_sete_casos_e_nas_duas_larguras(self):
        saida = self.passa("decisoes")
        self.assertEqual(saida.count("\npassou "), 14, saida)

    def test_volta_sem_defeito_passa_nos_sete_casos_e_nas_duas_larguras(self):
        saida = self.passa("volta")
        self.assertEqual(saida.count("\npassou "), 14, saida)

    def test_clique_duplo_que_envia_duas_vezes(self):
        self.quebra("clique duplo na opção", "decisoes", "--caso", "clique-duplo", "--plantar", "clique-duplo")

    def test_texto_que_estoura_390(self):
        for tela in ("decisoes", "volta"):
            with self.subTest(tela):
                self.quebra("texto enorme na tela", tela, "--caso", "texto-enorme", "--plantar", "largura")

    def test_falha_de_rede_sem_aviso(self):
        self.quebra("aviso de rede caída", "decisoes", "--caso", "rede-caida", "--plantar", "rede")


if __name__ == "__main__":
    unittest.main()
