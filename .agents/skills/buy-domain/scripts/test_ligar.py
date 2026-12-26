import json, os, socket, struct, subprocess, sys, tempfile, threading, unittest, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

SCRIPT = Path(__file__).with_name("ligar.py")
CHAVE = "chave-falsa-ABCDEF0123456789xyz"


def falso(modo, vistos, destino=None):
    contas = {"/zones?per_page=1": {"result": [{"account": {"id": "c1"}}]}}

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            vistos.append((self.command, self.path, self.headers.get("Authorization")))
            if modo == "redireciona":
                self.send_response(302)
                self.send_header("Location", destino + self.path)
                self.end_headers()
                return
            ok = self.headers.get("Authorization") == "Bearer " + CHAVE and modo not in ("recusa", "limite")
            if modo == "demora":
                threading.Event().wait(1.5)
            cartao = {"id": 1, "is_expired": modo == "vencido"}
            corpo = json.dumps(
                contas.get(self.path, [cartao] if "payment" in self.path and modo != "sem_cartao" else [])
            ).encode()
            self.send_response(200 if ok else 429 if modo == "limite" else 401)
            self.end_headers()
            self.wfile.write(corpo)

        def do_POST(self):
            vistos.append((self.command, self.path, self.headers.get("Authorization")))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *args):
            pass

    servidor = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    return servidor


class Pagina(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.env = Path(self.pasta.name) / "cfg" / "hostinger.env"
        self.vistos, self.outros, self.abertos, self.proc = [], [], [], None

    def tearDown(self):
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
        for s in self.abertos:
            s.shutdown()
        self.pasta.cleanup()

    def subir(self, modo="ok", horas="1", extra=()):
        destino = None
        if modo == "redireciona":
            alheio = falso("ok", self.outros)
            self.abertos.append(alheio)
            destino = "http://127.0.0.1:%d" % alheio.server_port
        api = falso(modo, self.vistos, destino)
        self.abertos.append(api)
        base = "http://127.0.0.1:%d" % api.server_port
        ambiente = dict(
            os.environ,
            HOSTINGER_ENV=str(self.env),
            CF_ENV=str(self.env.with_name("cloudflare.env")),
            HOSTINGER_API_BASE=base,
            CF_API_BASE=base,
        )
        self.proc = subprocess.Popen(
            [sys.executable, "-I", str(SCRIPT), "--host", "127.0.0.1", "--porta", "0", "--horas", horas, *extra],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            env=ambiente,
        )
        self.url = self.proc.stdout.readline().strip()
        self.origem = self.url.rsplit("/", 1)[0]
        return self.url

    def pedir(self, url, corpo=None, origem="mesma"):
        cabecalhos = {"Content-Type": "application/json"}
        if corpo is not None:
            cabecalhos["Origin"] = self.origem if origem == "mesma" else "http://evil.example"
        pedido = urllib.request.Request(
            url, data=json.dumps(corpo).encode() if corpo is not None else None, headers=cabecalhos
        )
        try:
            with urllib.request.urlopen(pedido, timeout=20) as r:
                return r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()

    def ligar(self, chave=CHAVE, origem="mesma"):
        return self.pedir(self.url + "/ligar", {"hostinger": chave}, origem)

    def test_pagina_so_no_caminho_secreto_e_sem_a_chave(self):
        self.subir()
        codigo, texto = self.pedir(self.url)
        self.assertEqual(codigo, 200)
        self.assertIn("Página temporária", texto)
        self.assertIn("hpanel.hostinger.com/profile/api", texto)
        self.assertEqual(self.pedir(self.origem + "/errado")[0], 404)
        self.assertEqual(self.pedir(self.origem + "/")[0], 404)

    def test_pagina_diz_o_prazo_que_foi_pedido(self):
        for horas, frase in (("2", "vale 2 horas"), ("1", "vale 1 hora e"), ("0.5", "vale 30 minutos")):
            self.subir(horas=horas)
            self.assertIn(frase, self.pedir(self.url)[1])
            self.assertNotIn("24 horas", self.pedir(self.url)[1])
            self.proc.kill()
            self.proc.wait()
            self.proc.stdout.close()

    def test_origem_https_nunca_vale_nem_pedindo_https(self):
        self.subir(extra=("--https",))
        host, porta = self.origem[len("http://") :].split(":")
        corpo = json.dumps({"hostinger": CHAVE}).encode()
        with socket.create_connection((host, int(porta))) as c:
            c.sendall(
                (
                    "POST %s/ligar HTTP/1.1\r\nHost: %s:%s\r\nOrigin: https://%s:%s\r\nContent-Type: application/json\r\nContent-Length: %d\r\nConnection: close\r\n\r\n"
                    % (self.url[len(self.origem) :], host, porta, host, porta, len(corpo))
                ).encode()
                + corpo
            )
            self.assertEqual(c.recv(20).split()[1], b"403")
        self.assertEqual(self.vistos, [])

    def test_endereco_fora_da_tailnet_e_recusado(self):
        for host in ("0.0.0.0", "203.0.113.7"):
            feito = subprocess.run(
                [sys.executable, "-I", str(SCRIPT), "--host", host, "--porta", "0"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            self.assertNotEqual(feito.returncode, 0)
            self.assertNotIn("http://", feito.stdout)

    def test_uma_chave_agora_outra_depois_e_cada_uma_grava_uma_vez(self):
        self.subir()
        primeira = json.loads(self.ligar()[1])
        self.assertEqual((primeira["ok"], primeira["faltam"]), (True, ["cloudflare"]))
        repetida = json.loads(self.ligar("outra-chave-ABCDEF0123456789")[1])
        self.assertEqual(repetida["chaves"], {})
        self.assertIn(CHAVE, self.env.read_text())
        segunda = json.loads(self.pedir(self.url + "/ligar", {"cloudflare": CHAVE})[1])
        self.assertEqual((segunda["ok"], segunda["faltam"], segunda["fechou"]), (True, [], True))
        self.assertEqual(self.proc.wait(timeout=10), 0)

    def test_falha_de_disco_vira_frase_e_a_pagina_continua(self):
        (Path(self.pasta.name) / "cfg").write_text("isto é um arquivo")
        self.subir()
        corpo = json.loads(self.ligar()[1])
        self.assertIn("gravar", corpo["chaves"]["hostinger"]["erro"])
        self.assertIsNone(self.proc.poll())

    def test_conexao_parada_e_fechada(self):
        self.subir()
        host, porta = self.origem[len("http://") :].split(":")
        with socket.create_connection((host, int(porta))) as c:
            c.settimeout(15)
            self.assertEqual(c.recv(1), b"")

    def test_liga_as_duas_grava_600_diz_que_tem_cartao_e_desliga(self):
        self.subir()
        codigo, texto = self.pedir(self.url + "/ligar", {"hostinger": CHAVE, "cloudflare": CHAVE})
        corpo = json.loads(texto)
        self.assertEqual((codigo, corpo["ok"], corpo["chaves"]["hostinger"]["pagamento"]), (200, True, True))
        self.assertEqual(self.env.read_text(), "HOSTINGER_API_TOKEN=%s\n" % CHAVE)
        self.assertEqual(oct(self.env.stat().st_mode)[-3:], "600")
        self.assertEqual(self.proc.wait(timeout=10), 0)
        with self.assertRaises(OSError):
            self.pedir(self.url)
        self.assertTrue(all(v[0] == "GET" or v[1].endswith("/registrar/domain-check") for v in self.vistos))

    def test_sem_cartao_avisa_sem_mostrar_dados(self):
        self.subir("sem_cartao")
        corpo = json.loads(self.ligar()[1])
        self.assertEqual((corpo["ok"], corpo["chaves"]["hostinger"]["pagamento"]), (True, False))
        self.assertNotIn(CHAVE, json.dumps(corpo))

    def test_origem_de_outro_site_e_recusada_sem_chamar_a_hostinger(self):
        self.subir()
        self.assertEqual(self.ligar(origem="outra")[0], 403)
        self.assertEqual((self.vistos, self.env.exists()), ([], False))

    def test_chave_recusada_nao_grava_e_cinco_erros_desligam(self):
        self.subir("recusa")
        for _ in range(5):
            self.assertFalse(json.loads(self.ligar()[1])["ok"])
        self.assertFalse(self.env.exists())
        self.assertEqual(self.proc.wait(timeout=10), 0)

    def test_lixo_no_lugar_da_chave_nao_chama_a_hostinger(self):
        self.subir()
        self.assertFalse(json.loads(self.ligar("curta")[1])["ok"])
        self.assertEqual(self.vistos, [])

    def test_redirecionamento_para_outro_site_nao_leva_a_chave(self):
        self.subir("redireciona")
        self.assertFalse(json.loads(self.ligar()[1])["ok"])
        self.assertEqual((self.outros, self.env.exists()), ([], False))

    def test_cliente_que_derruba_a_conexao_nao_deixa_o_servidor_ligado(self):
        self.subir("demora")
        host, porta = self.origem[len("http://") :].split(":")
        corpo = json.dumps({"hostinger": CHAVE, "cloudflare": CHAVE}).encode()
        with socket.create_connection((host, int(porta))) as c:
            c.sendall(
                (
                    "POST %s/ligar HTTP/1.1\r\nHost: %s:%s\r\nOrigin: %s\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n"
                    % (self.url[len(self.origem) :], host, porta, self.origem, len(corpo))
                ).encode()
                + corpo
            )
            c.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        self.assertEqual(self.proc.wait(timeout=20), 0)
        self.assertTrue(self.env.exists())

    def test_erro_da_hostinger_nao_manda_criar_outra_chave_nem_conta_como_recusa(self):
        self.subir("limite")
        for _ in range(6):
            corpo = json.loads(self.ligar()[1])
            self.assertNotIn("Crie outra", corpo["chaves"]["hostinger"]["erro"])
        self.assertIsNone(self.proc.poll())

    def test_cartao_vencido_nao_conta_como_salvo(self):
        self.subir("vencido")
        self.assertFalse(json.loads(self.ligar()[1])["chaves"]["hostinger"]["pagamento"])

    def test_content_length_negativo_nao_le_alem_do_limite(self):
        self.subir()
        host, porta = self.origem[len("http://") :].split(":")
        with socket.create_connection((host, int(porta))) as c:
            c.sendall(
                (
                    "POST %s/ligar HTTP/1.1\r\nHost: %s:%s\r\nOrigin: %s\r\nContent-Length: -1\r\n\r\n"
                    % (self.url[len(self.origem) :], host, porta, self.origem)
                ).encode()
            )
            self.assertIn(b"200", c.recv(200))

    def test_prazo_vencido_fecha(self):
        self.subir(horas="0.0003")
        self.assertEqual(self.proc.wait(timeout=10), 0)

    def test_a_chave_nao_aparece_em_log_nem_em_arquivo_algum(self):
        self.subir()
        self.pedir(self.url + "/ligar", {"hostinger": CHAVE, "cloudflare": CHAVE})
        saida = self.proc.stdout.read()
        self.assertNotIn(CHAVE, saida)
        achados = [p for p in Path(self.pasta.name).rglob("*") if p.is_file() and CHAVE in p.read_text(errors="ignore")]
        self.assertEqual(sorted(achados), [self.env.with_name("cloudflare.env"), self.env])


if __name__ == "__main__":
    unittest.main()
