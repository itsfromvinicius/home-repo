import glob
import http.client
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import unittest
from unittest import mock

from scripts.crew_pasta import pasta_temporaria
from scripts.test_crew_decisoes import CASA, DecisoesCase

AQUI = os.path.dirname(os.path.abspath(__file__))
CABECA = {"Host": "maquina.teste:8457", "Origin": CASA, "Content-Type": "application/json"}


class TrocaDeCodigo(DecisoesCase):
    def setUp(self):
        super().setUp()
        self.copia = pasta_temporaria(self, "crew-servidor-")
        self.codigo = os.path.join(self.copia, "scripts")
        shutil.copytree(AQUI, self.codigo, ignore=shutil.ignore_patterns("test_*", "__pycache__", "node_modules"))
        for arquivo in glob.glob(os.path.join(AQUI, "..", "*.json")):
            shutil.copy(arquivo, self.copia)
        with socket.socket() as livre:
            livre.bind(("127.0.0.1", 0))
            self.porta = livre.getsockname()[1]
        self.crew.module("crew_volta").conectar = lambda: None

    def subir(self):
        comando = [sys.executable, os.path.join(self.codigo, "crew.py"), "decisoes", "--servir"]
        processo = subprocess.Popen(
            [*comando, "--porta", str(self.porta), "--origem", CASA],
            env=dict(os.environ, CREW_STATE_DIR=self.state),
            stdout=subprocess.DEVNULL,
        )
        self.addCleanup(processo.wait)
        self.addCleanup(processo.kill)
        limite = time.monotonic() + 20
        while not self.atende():
            self.assertIsNone(processo.poll(), "o servidor não subiu")
            self.assertLess(time.monotonic(), limite, "o servidor não subiu")
            time.sleep(0.05)
        return processo

    def atende(self):
        try:
            socket.create_connection(("127.0.0.1", self.porta), timeout=1).close()
        except OSError:
            return False
        return True

    def lista(self):
        conexao = http.client.HTTPConnection("127.0.0.1", self.porta, timeout=10)
        self.addCleanup(conexao.close)
        conexao.request("GET", "/api/lista", headers=CABECA)
        resposta = conexao.getresponse()
        return resposta, json.loads(resposta.read())

    def trocar_o_codigo(self):
        caminho = os.path.join(self.codigo, "crew_decisoes_servidor.py")
        with open(caminho, encoding="utf-8") as f:
            texto = f.read()
        with open(caminho, "w", encoding="utf-8") as f:
            f.write(texto.replace('"X-Frame-Options": "DENY",', '"X-Frame-Options": "DENY", "X-Versao": "nova",'))

    def test_sem_mudanca_no_codigo_o_servidor_continua_no_ar(self):
        processo = self.subir()
        with self.assertRaises(subprocess.TimeoutExpired):
            processo.wait(timeout=7)
        self.assertEqual(self.lista()[0].status, 200)

    def test_troca_responde_o_envio_em_andamento_sai_e_volta_com_o_codigo_novo(self):
        ident = self.perguntar()
        corpo = json.dumps(dict(id=ident, versao=self.crew.decisions()[ident]["at"], opcao="Sim")).encode()
        processo = self.subir()
        self.assertIsNone(self.lista()[0].getheader("X-Versao"))
        envio = http.client.HTTPConnection("127.0.0.1", self.porta, timeout=30)
        self.addCleanup(envio.close)
        envio.putrequest("POST", "/api/responder", skip_host=True)
        for nome, valor in dict(CABECA, **{"Content-Length": str(len(corpo))}).items():
            envio.putheader(nome, valor)
        envio.endheaders(corpo[:5])
        self.trocar_o_codigo()
        limite = time.monotonic() + 15
        while self.atende():
            self.assertLess(time.monotonic(), limite, "o servidor não notou a troca")
            time.sleep(0.1)
        time.sleep(0.5)
        self.assertIsNone(processo.poll(), "saiu sem esperar o envio")
        envio.send(corpo[5:])
        self.assertEqual(envio.getresponse().status, 200)
        self.assertEqual(processo.wait(timeout=15), 0)
        self.assertEqual(self.crew.decisions()[ident]["answer"], "Sim")
        self.subir()
        resposta, lida = self.lista()
        self.assertEqual(resposta.getheader("X-Versao"), "nova")
        self.assertEqual([r["id"] for r in lida["respondidas"]], [ident])

    def test_a_rodada_em_andamento_termina_antes_de_sair(self):
        porteiro = self.crew.module("crew_decisoes_servidor")
        comecou, feitas = threading.Event(), []

        def rodada():
            comecou.set()
            time.sleep(2)
            feitas.append("inteira")

        def carimbos():
            return "novo" if comecou.is_set() else "velho"

        with (
            mock.patch.object(porteiro, "CODIGO_S", 0.02),
            mock.patch.object(self.d, "rodada", rodada),
            mock.patch.object(self.crew.module("crew_recarga"), "carimbos", carimbos),
        ):
            saida = porteiro.servir(self.porta, [CASA])
        self.assertEqual(feitas, ["inteira"])
        self.assertEqual(saida, dict(ok=True, reload="the code changed"))

    def test_rodada_presa_nao_impede_a_saida(self):
        porteiro = self.crew.module("crew_decisoes_servidor")
        comecou, soltar = threading.Event(), threading.Event()
        self.addCleanup(soltar.set)

        def rodada():
            comecou.set()
            soltar.wait(30)

        def carimbos():
            return "novo" if comecou.is_set() else "velho"

        with (
            mock.patch.object(porteiro, "CODIGO_S", 0.02),
            mock.patch.object(porteiro, "ENVIOS_S", 0.3),
            mock.patch.object(self.d, "rodada", rodada),
            mock.patch.object(self.crew.module("crew_recarga"), "carimbos", carimbos),
        ):
            servindo = threading.Thread(target=porteiro.servir, args=(self.porta, [CASA]), daemon=True)
            servindo.start()
            servindo.join(5)
            self.assertFalse(servindo.is_alive(), "a rodada presa segurou a saída")

    def test_envio_na_fila_do_sistema_recebe_resposta_antes_de_sair(self):
        porteiro, ident = self.crew.module("crew_decisoes_servidor"), self.perguntar()
        corpo = json.dumps(dict(id=ident, versao=self.crew.decisions()[ident]["at"], opcao="Sim"))
        servidor = porteiro.montar(self.porta, [CASA])
        envios = [http.client.HTTPConnection("127.0.0.1", self.porta, timeout=10) for _ in range(3)]
        for envio in envios:
            self.addCleanup(envio.close)
        envios[0].request("POST", "/api/responder", corpo, CABECA)
        for envio in envios[1:]:
            envio.request("GET", "/api/lista", headers=CABECA)
        with (
            mock.patch.object(servidor, "serve_forever"),
            mock.patch.object(porteiro, "montar", return_value=servidor),
            mock.patch.object(porteiro, "sair_na_troca"),
            mock.patch.object(self.d, "rodada"),
        ):
            porteiro.servir(self.porta, [CASA])
        vistos = []
        for envio in envios:
            try:
                vistos.append(envio.getresponse().status)
            except OSError:
                vistos.append("sem resposta")
        self.assertEqual(vistos, [200, 200, 200])
        self.assertEqual(self.crew.decisions()[ident]["answer"], "Sim")


if __name__ == "__main__":
    unittest.main()
