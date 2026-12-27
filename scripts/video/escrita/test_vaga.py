import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from scripts.video.escrita import vaga

AGY = """#!{python}
import json, os, sys, time
from pathlib import Path
pedido = json.loads(sys.stdin.read())["message"]["content"]
diario = Path(__file__).parent / "diario.txt"
def anotar(que):
    with open(diario, "a") as arquivo:
        arquivo.write(f"{{que}} {{pedido}} {{os.getpid()}}\\n")
anotar("entra")
while pedido == "trava" and not (diario.parent / "solta").exists():
    time.sleep(0.02)
anotar("sai")
print(json.dumps({{"event": "result", "result": {{"status": "SUCCESS", "response": pedido}}}}))
"""
PEDIR = "import sys; from scripts.video.escrita import neon; print(neon.perguntar('m', sys.argv[2], sys.argv[1]))"


class Vaga(unittest.TestCase):
    def setUp(self):
        self.casa = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.casa / "bin").mkdir()
        programa = self.casa / "bin/agy"
        programa.write_text(AGY.format(python=sys.executable), encoding="utf-8")
        programa.chmod(0o755)
        self.enterContext(mock.patch.dict(os.environ, {"AGY_HOME": str(self.casa), vaga.VARIAVEL: str(self.casa / "vagas")}))

    def pedir(self, papel, pedido):
        processo = subprocess.Popen([sys.executable, "-c", PEDIR, papel, pedido], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.addCleanup(processo.communicate)
        self.addCleanup(processo.kill)
        return processo

    def diario(self):
        arquivo = self.casa / "bin/diario.txt"
        return [linha.split() for linha in arquivo.read_text().splitlines()] if arquivo.exists() else []

    def esperar(self, condicao):
        ate = time.monotonic() + 20
        while not condicao():
            self.assertLess(time.monotonic(), ate, self.diario())
            time.sleep(0.02)

    def senhas(self, papel):
        return len(list((self.casa / "vagas" / papel).glob("*.senha")))

    def test_mutante_cinco_pedidos_juntos_viram_fila_na_ordem_de_chegada(self):
        ordem, processos = ["trava", "1", "2", "3", "4"], []
        for n, pedido in enumerate(ordem, 1):
            processos.append(self.pedir("escritor", pedido))
            self.esperar(lambda n=n: self.senhas("escritor") == n)
        self.esperar(self.diario)
        (self.casa / "bin/solta").touch()
        self.assertEqual([p.wait(30) for p in processos], [0] * 5)
        self.assertEqual([linha[:2] for linha in self.diario()], [[que, pedido] for pedido in ordem for que in ("entra", "sai")])
        self.assertEqual(self.senhas("escritor"), 0)

    def test_mutante_processo_morto_solta_a_vaga_e_leva_o_neon_dele_junto(self):
        preso = self.pedir("revisor", "trava")
        self.esperar(self.diario)
        do_neon = int(self.diario()[0][2])
        seguinte = self.pedir("revisor", "b")
        self.esperar(lambda: self.senhas("revisor") == 2)
        preso.send_signal(signal.SIGKILL)
        self.assertEqual(seguinte.wait(20), 0)
        self.esperar(lambda: not self.vivo(do_neon))

    def vivo(self, pid):
        try:
            return Path(f"/proc/{pid}/stat").read_text().split()[2] != "Z"
        except OSError:
            return False

    def test_mutante_os_dois_papeis_nao_se_esperam(self):
        self.pedir("escritor", "trava")
        self.esperar(self.diario)
        self.assertEqual(self.pedir("revisor", "b").wait(20), 0)

    def test_so_existem_dois_papeis(self):
        with self.assertRaises(vaga.PapelDesconhecido), vaga.vaga("leitor"):
            pass
