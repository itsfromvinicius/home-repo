import http.client
import ipaddress
import socket
import time
import urllib.error
import urllib.request
import urllib.robotparser
import zlib
from urllib.parse import urlsplit

AGENTE = "home-radar/1.0 (leitura publica)"
TETO = 12_000_000
PRAZO = 30


class Falhou(RuntimeError):
    def __init__(self, motivo, espera=0):
        super().__init__(motivo)
        self.espera = espera


def aceito(url, hosts):
    partes = urlsplit(url)
    return partes.scheme == "https" and partes.hostname in hosts and partes.port in (None, 443)


def _conferir(url, hosts):
    if not aceito(url, hosts):
        raise Falhou("endereço fora da fonte")
    enderecos = socket.getaddrinfo(urlsplit(url).hostname, 443, proto=socket.IPPROTO_TCP)
    if not all(ipaddress.ip_address(endereco[4][0]).is_global for endereco in enderecos):
        raise Falhou("endereço fora da internet pública")


class _Saltos(urllib.request.HTTPRedirectHandler):
    def __init__(self, hosts):
        self.hosts = hosts

    def redirect_request(self, req, *resposta):
        _conferir(resposta[-1], self.hosts)
        return super().redirect_request(req, *resposta)


def _abrir(pedido, hosts):
    _conferir(pedido.full_url, hosts)
    with urllib.request.build_opener(_Saltos(hosts)).open(pedido, timeout=PRAZO) as resposta:
        corpo = resposta.read(TETO + 1)
        cabecalhos = {nome.lower(): valor for nome, valor in resposta.headers.items()}
    if cabecalhos.get("content-encoding") == "gzip":
        corpo = zlib.decompressobj(wbits=31).decompress(corpo, TETO + 1)
    if len(corpo) > TETO:
        raise Falhou("resposta grande demais")
    return corpo.decode("utf-8", "replace"), cabecalhos


def baixar(url, guardado=None, hosts=()):
    cabecalhos = {"User-Agent": AGENTE, "Accept-Encoding": "gzip", **(guardado or {})}
    try:
        corpo, voltou = _abrir(urllib.request.Request(url, headers=cabecalhos), hosts or (urlsplit(url).hostname,))
    except urllib.error.HTTPError as erro:
        if erro.code == 304:
            return None, guardado or {}
        depois = erro.headers.get("Retry-After", "")
        espera = int(depois) if depois.isdigit() else 0
        if erro.code in (403, 429, 503):
            espera = max(espera, 3600)
        raise Falhou(f"HTTP {erro.code}", espera) from None
    except (OSError, zlib.error, http.client.HTTPException) as erro:
        raise Falhou(type(erro).__name__) from None
    condicao = {}
    if "etag" in voltou:
        condicao["If-None-Match"] = voltou["etag"]
    if "last-modified" in voltou:
        condicao["If-Modified-Since"] = voltou["last-modified"]
    return corpo, condicao


def permitido(url, guardados, baixar=baixar):
    partes = urlsplit(url)
    base = f"{partes.scheme}://{partes.netloc}"
    visto = guardados.get(base)
    if not visto or time.time() - visto["em"] > 86400:
        try:
            texto = baixar(f"{base}/robots.txt")[0]
        except Falhou as erro:
            if not str(erro).startswith("HTTP 4"):
                raise Falhou(f"robots.txt não respondeu ({erro})", erro.espera) from None
            texto = ""
        visto = guardados[base] = {"em": time.time(), "texto": texto}
    regras = urllib.robotparser.RobotFileParser()
    regras.parse(visto["texto"].splitlines())
    return regras.can_fetch(AGENTE, url)
