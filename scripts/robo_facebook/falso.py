import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

NOME, PERFIL = "Pessoa de Teste", "100001"
PAGINA = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")


class _Atendente(BaseHTTPRequestHandler):
    def _responder(self, corpo, codigo=200, destino=""):
        self.send_response(codigo)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        if destino:
            self.send_header("Location", destino)
        self.end_headers()
        self.wfile.write(corpo.encode())

    def do_GET(self):
        caminho, falso = urlsplit(self.path).path, self.server
        falso.abertas.append(caminho)
        if caminho == "/me":
            desvio = {"login": "/login/", "checkpoint": "/checkpoint/1", "outra_conta": "/profile.php?id=999"}.get(
                falso.falha
            )
            return self._responder("", 302, desvio or f"/profile.php?id={PERFIL}")
        if caminho in ("/login/", "/checkpoint/1"):
            return self._responder("<h1>Log in</h1>")
        if caminho == "/profile.php":
            return self._responder(falso.montar(falso.no_ar, sozinho=False))
        if "/posts/" in caminho:
            return self._responder(
                falso.montar([p for p in falso.no_ar if p["id"] == caminho.rsplit("/", 1)[1]], sozinho=True)
            )
        return self._responder("", 404)

    def do_POST(self):
        dados = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/apagar":
            self.server.apagar(dados["id"])
        else:
            self.server.publicar(dados)
        self._responder("ok")

    def log_message(self, *_):
        pass


class FacebookFalso(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), _Atendente)
        self.falha, self.envios, self.no_ar, self.abertas = "", [], [], []
        self.exclusoes = []
        self.base = f"http://127.0.0.1:{self.server_port}"
        threading.Thread(target=self.serve_forever, args=(0.01,), daemon=True).start()

    def montar(self, posts, sozinho):
        trocas = {
            "__NOME__": NOME,
            "__FALHA__": self.falha,
            "__SOZINHO__": json.dumps(sozinho),
            "__POSTS__": json.dumps(posts).replace("<", "\\u003c"),
        }
        pagina = PAGINA
        for marca, valor in trocas.items():
            pagina = pagina.replace(marca, valor)
        return pagina

    def publicar(self, post):
        self.envios.append(post)
        if self.falha != "perdido":
            self.no_ar.insert(0, post | {"id": f"pfbid{len(self.envios)}"})

    def apagar(self, numero):
        self.exclusoes.append(numero)
        if self.falha != "continua":
            self.no_ar[:] = [p for p in self.no_ar if p["id"] != numero]

    def fechar(self):
        self.shutdown()
        self.server_close()
