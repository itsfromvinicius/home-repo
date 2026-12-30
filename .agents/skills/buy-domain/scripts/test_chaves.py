import json, os, pty, select, stat, subprocess, sys, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

SCRIPT = Path(__file__).with_name("chaves.py")
BOM = "tok-bom-123"


class Falso(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.headers.get("Authorization") != "Bearer " + BOM:
            self.send_response(401)
            self.end_headers()
            return
        if self.path == "/api/domains/v1/whois" and self.server.sem_whois:
            self.send_response(403)
            self.end_headers()
            return
        corpo = {
            "/api/billing/v1/payment-methods": [{"id": 1}],
            "/api/domains/v1/whois": [{"id": 7}, {"id": 8}],
            "/zones?per_page=1": {"result": [{"account": {"id": "c1"}}]},
        }.get(self.path, [])
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(corpo).encode())

    def do_POST(self):
        self.send_response(403 if self.server.sem_registrar else 200)
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *args):
        pass


class Token(unittest.TestCase):
    def setUp(self):
        self.servidor = HTTPServer(("127.0.0.1", 0), Falso)
        self.servidor.sem_whois = self.servidor.sem_registrar = False
        threading.Thread(target=self.servidor.serve_forever, daemon=True).start()
        self.pasta = tempfile.TemporaryDirectory()
        self.env = Path(self.pasta.name) / "segredos" / "hostinger.env"

    def tearDown(self):
        self.servidor.shutdown()
        self.pasta.cleanup()

    def ambiente(self):
        base = "http://127.0.0.1:%d" % self.servidor.server_port
        return dict(
            os.environ,
            HOSTINGER_ENV=str(self.env),
            CF_ENV=str(self.env.with_name("cloudflare.env")),
            HOSTINGER_API_BASE=base,
            CF_API_BASE=base,
        )

    def colar(self, token, fornecedor="hostinger"):
        mestre, escravo = pty.openpty()
        processo = subprocess.Popen(
            [sys.executable, "-I", str(SCRIPT), fornecedor],
            stdin=escravo,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env=self.ambiente(),
            start_new_session=True,
        )
        aviso = b""
        while b"(hidden): " not in aviso:
            pedaco = os.read(processo.stdout.fileno(), 1)
            self.assertTrue(pedaco, aviso)
            aviso += pedaco
        os.write(mestre, (token + "\n").encode())
        saida = (aviso + processo.communicate(timeout=30)[0]).decode()
        terminal = b""
        while select.select([mestre], [], [], 0.2)[0]:
            terminal += os.read(mestre, 1024)
            if not terminal:
                break
        os.close(escravo)
        os.close(mestre)
        return processo.returncode, saida + terminal.decode(errors="replace")

    def test_token_bom_grava_600_conta_e_nao_aparece_na_saida_nem_no_terminal(self):
        codigo, saida = self.colar(BOM)
        self.assertEqual(codigo, 0, saida)
        self.assertEqual(self.env.read_text(), "HOSTINGER_API_TOKEN=%s\n" % BOM)
        self.assertEqual(stat.S_IMODE(self.env.stat().st_mode), 0o600)
        self.assertNotIn(BOM, saida)
        self.assertIn("Usable payment method: yes. WHOIS profiles: 2.", saida)

    def test_cloudflare_grava_no_arquivo_dela(self):
        codigo, saida = self.colar(BOM, "cloudflare")
        self.assertEqual(codigo, 0, saida)
        self.assertEqual(self.env.with_name("cloudflare.env").read_text(), "CF_API_TOKEN=%s\n" % BOM)
        self.assertFalse(self.env.exists())

    def test_cloudflare_sem_permissao_de_registrar_nao_grava(self):
        self.servidor.sem_registrar = True
        codigo, saida = self.colar(BOM, "cloudflare")
        self.assertEqual(codigo, 1, saida)
        self.assertIn("Registrar Domains", saida)
        self.assertFalse(self.env.with_name("cloudflare.env").exists())

    def test_sem_leitura_do_whois_nao_grava(self):
        self.servidor.sem_whois = True
        codigo, saida = self.colar(BOM)
        self.assertEqual(codigo, 1, saida)
        self.assertFalse(self.env.exists())

    def test_sobra_com_modo_aberto_nao_passa_o_modo_para_a_chave(self):
        self.env.parent.mkdir()
        sobra = self.env.with_name("hostinger.env.novo")
        sobra.write_text("velho")
        sobra.chmod(0o644)
        self.assertEqual(self.colar(BOM)[0], 0)
        self.assertEqual(stat.S_IMODE(self.env.stat().st_mode), 0o600)

    def test_aspas_tipograficas_viram_frase_e_nao_traceback(self):
        codigo, saida = self.colar("\u201c" + BOM + "\u201d")
        self.assertEqual(codigo, 1, saida)
        self.assertNotIn("Traceback", saida)
        self.assertFalse(self.env.exists())

    def test_token_recusado_nao_grava(self):
        codigo, saida = self.colar("tok-ruim")
        self.assertEqual(codigo, 1, saida)
        self.assertFalse(self.env.exists())
        self.assertNotIn("tok-ruim", saida)

    def test_sem_terminal_recusa(self):
        feito = subprocess.run(
            [sys.executable, "-I", str(SCRIPT), "hostinger"],
            input=BOM,
            capture_output=True,
            text=True,
            env=self.ambiente(),
        )
        self.assertEqual(feito.returncode, 2)
        self.assertFalse(self.env.exists())


if __name__ == "__main__":
    unittest.main()
