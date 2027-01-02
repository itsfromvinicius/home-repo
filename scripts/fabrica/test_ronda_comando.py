import json
import os
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

RAIZ = Path(__file__).resolve().parents[2]
REPO = "/repos/itsfromvinicius/PerpetualMiner/"
DONA = {"login": "dona", "id": 1}
PEDIDO = {"name": "agent:implement"}
ISSUE = {"number": 7, "state": "open", "user": DONA, "labels": [PEDIDO]}
EVENTO = {"event": "labeled", "label": PEDIDO, "actor": DONA, "created_at": "2027-01-01T00:00:00Z"}


class GitHub(BaseHTTPRequestHandler):
    def responder(self):
        tamanho = int(self.headers.get("Content-Length") or 0)
        corpo = json.loads(self.rfile.read(tamanho) or "null")
        self.server.chamadas.append((self.command, self.path, corpo, self.headers["Authorization"]))
        partes = urlsplit(self.path)
        dado = []
        if partes.path.endswith("/permission"):
            dado = {"permission": "write", "user": DONA}
        elif partes.path.endswith("/events"):
            dado = [EVENTO]
        elif partes.path.endswith("/issues") and parse_qs(partes.query)["labels"] == [PEDIDO["name"]]:
            dado = [ISSUE]
        texto = json.dumps(dado).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(texto)))
        self.end_headers()
        self.wfile.write(texto)

    do_GET = do_POST = do_PATCH = do_DELETE = responder

    def log_message(self, *_):
        pass


class ComandoDaRonda(unittest.TestCase):
    def setUp(self):
        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), GitHub)
        self.servidor.chamadas = []
        threading.Thread(target=self.servidor.serve_forever, daemon=True).start()
        self.addCleanup(self.servidor.server_close)
        self.addCleanup(self.servidor.shutdown)

    def rodar(self, **variaveis):
        self.servidor.chamadas.clear()
        ambiente = {
            "PATH": os.environ["PATH"],
            "GITHUB_API_URL": f"http://127.0.0.1:{self.servidor.server_port}",
            "GITHUB_REPOSITORY": "itsfromvinicius/home-repo",
            "FILA_PAT": "chave-de-teste",
            "VARIAVEIS": json.dumps(variaveis),
            "no_proxy": "127.0.0.1",
        }
        comando = [sys.executable, "-m", "scripts.fabrica.ronda"]
        feito = subprocess.run(comando, cwd=RAIZ, env=ambiente, capture_output=True, text=True, check=False)
        self.assertEqual(feito.returncode, 0, feito.stderr)
        return list(self.servidor.chamadas)

    def test_so_toca_o_repositorio_com_os_dois_botoes_ligados(self):
        botao = "FABRICA_AGENTE_PERPETUALMINER"
        for variaveis in (
            {"FABRICA_AGENTES": "ligada"},
            {"FABRICA_AGENTES": "ligada", botao: "desligada"},
            {"FABRICA_AGENTES": "desligada", botao: "ligada"},
        ):
            self.assertEqual(self.rodar(**variaveis), [], variaveis)
        chamadas = self.rodar(**{"FABRICA_AGENTES": "ligada", botao: "ligada"})
        for _, caminho, _, chave in chamadas:
            self.assertTrue(caminho.startswith(REPO), caminho)
            self.assertEqual(chave, "Bearer chave-de-teste")
        escritas = [(metodo, caminho) for metodo, caminho, _, _ in chamadas if metodo != "GET"]
        self.assertEqual(escritas, [("POST", f"{REPO}issues/7/labels"), ("POST", f"{REPO}issues/7/comments")])
        self.assertIn("Aceito", chamadas[-1][2]["body"])


if __name__ == "__main__":
    unittest.main()
