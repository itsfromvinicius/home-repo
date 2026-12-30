import base64
import hashlib
import json

from scripts.posts_x import revisar


def _ler(pasta, arquivo):
    corpo = arquivo.read_bytes()
    return revisar.com_barra(pasta, corpo) if arquivo.suffix == ".html" else corpo


def ler(pasta, arquivo):
    corpo = _ler(pasta, arquivo)
    if arquivo.name != "sw.js":
        return corpo
    integridade = {}
    for item in sorted(arquivo.parent.iterdir()):
        if item.suffix not in {".html", ".mjs", ".css", ".woff2", ".webmanifest", ".png"} or not item.is_file():
            continue
        nome = "./" if item.name == "index.html" else item.name
        soma = hashlib.sha256(_ler(pasta, item)).digest()
        integridade[nome] = "sha256-" + base64.b64encode(soma).decode()
    lista = json.dumps(integridade).encode()
    versao = hashlib.sha256(lista + corpo).hexdigest().encode()
    return corpo.replace(b'"__ARQUIVOS__"', lista).replace(b"__VERSAO__", versao)
