import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

SCRIPT = Path(__file__).with_name("cf_domain.py")


def servir(vistos, destino=None):
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            vistos.append(self.headers.get("Authorization"))
            self.send_response(302 if destino else 200)
            if destino:
                self.send_header("Location", destino + self.path)
            self.end_headers()

        def log_message(self, *_):
            pass

    servidor = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    return servidor, "http://127.0.0.1:%d" % servidor.server_port


class ChamadaDaCloudflare(unittest.TestCase):
    def rodar(self, base):
        with tempfile.TemporaryDirectory() as pasta:
            env = Path(pasta) / "cf.env"
            env.write_text("CF_API_TOKEN=falso\n")
            return subprocess.run(
                [sys.executable, "-I", str(SCRIPT), "status", "ex.localhost"],
                capture_output=True,
                text=True,
                timeout=30,
                env=dict(os.environ, CF_ENV=str(env), CF_API_BASE=base),
            )

    def abrir(self, *args):
        servidor, base = servir(*args)
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.shutdown)
        return base

    def test_redirecionamento_nao_leva_o_token_para_outro_site(self):
        outros = []
        alheio = self.abrir(outros)
        self.rodar(self.abrir([], alheio))
        self.assertEqual(outros, [])

    def test_rede_fora_vira_frase_e_nao_traceback(self):
        feito = self.rodar("http://127.0.0.1:1")
        self.assertNotEqual(feito.returncode, 0)
        self.assertNotIn("Traceback", feito.stderr)
        self.assertIn("no usable answer from Cloudflare", feito.stderr)


if __name__ == "__main__":
    unittest.main()
