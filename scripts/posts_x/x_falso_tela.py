import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from scripts.posts_x import conta
from scripts.posts_x.vps_tela import EPOCA_DO_X

PAGINA = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")


class _Atendente(BaseHTTPRequestHandler):
    def _responder(self, tipo, corpo, codigo=200):
        self.send_response(codigo)
        self.send_header("Content-Type", f"{tipo}; charset=utf-8")
        self.end_headers()
        self.wfile.write(corpo.encode())

    def do_GET(self):
        caminho, falso = urlsplit(self.path).path, self.server
        if caminho == "/i/flow/login" or caminho == "/account/access":
            return self._responder("text/html", '<input name="text">')
        if caminho not in ("/compose/post", f"/{conta.ARROBA}") and "/status/" not in caminho:
            return self._responder("text/plain", "", 404)
        desvio = {"login": "/i/flow/login", "acesso": "/account/access"}.get(falso.falha)
        if desvio:
            self.send_response(302)
            self.send_header("Location", desvio)
            return self.end_headers()
        falso.abertas.append(caminho)
        self._responder("text/html", falso.montar(caminho))

    def do_POST(self):
        partes = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self._responder("application/json", json.dumps(self.server.publicar(partes)))

    def log_message(self, *_):
        pass


class TelaFalsa(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, falha=""):
        super().__init__(("127.0.0.1", 0), _Atendente)
        self.falha, self.envios, self.no_ar, self.abertas = falha, [], [], []
        self.base = f"http://127.0.0.1:{self.server_port}"
        threading.Thread(target=self.serve_forever, args=(0.01,), daemon=True).start()

    def montar(self, caminho):
        posts = [] if caminho == "/compose/post" else self.no_ar
        dono = f"{conta.ARROBA}_2" if self.falha == "outra_conta" else conta.ARROBA
        trocas = {"__CONTA__": dono, "__FALHA__": self.falha, "__POSTS__": json.dumps(posts).replace("<", "\\u003c")}
        pagina = PAGINA
        for marca, valor in trocas.items():
            pagina = pagina.replace(marca, valor)
        return pagina

    def publicar(self, partes):
        self.envios.append(partes)
        so_uma, nenhuma = ("metade", "pisca_limite_metade", "pisca_na_thread"), ("perdido", "pisca_no_perfil")
        saem = partes[:1] if self.falha in so_uma else [] if self.falha in nenhuma else partes
        numero = (int(time.time() * 1000) - EPOCA_DO_X) << 22
        novos = [parte | {"id": str(numero + n)} for n, parte in enumerate(saem)]
        self.no_ar += novos
        return novos

    def fechar(self):
        self.shutdown()
        self.server_close()
