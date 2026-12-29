import datetime
import json
import os
import urllib.parse

from scripts.decisoes_ensaio import itens

TELA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tela")
INDICE = os.path.join(os.path.dirname(os.path.dirname(TELA)), "decisoes", "index.html")
MAPAS = os.path.join(TELA, "mapas.json")
ARQUIVOS = {"/historico.js": "text/javascript", "/historico.css": "text/css"}


def ler(caminho):
    with open(caminho, "rb") as f:
        return f.read()


def pagina():
    estilo = b'<link rel="stylesheet" href="/historico.css">\n</head>'
    roteiro = b'<script src="/historico.js"></script>\n</body>'
    return ler(INDICE).replace(b"</head>", estilo).replace(b"</body>", roteiro)


def atendente(crew):
    def atender(caminho):
        partes = urllib.parse.urlsplit(caminho)
        if caminho == "/":
            return "text/html", pagina()
        if partes.path in ARQUIVOS:
            return ARQUIVOS[partes.path], ler(os.path.join(TELA, partes.path[1:]))
        if partes.path != "/api/historico":
            return None
        busca = urllib.parse.parse_qs(partes.query).get("busca", [""])[0]
        achados = itens(crew.decisions().values(), json.loads(ler(MAPAS)), datetime.date.today(), busca)
        return "application/json", json.dumps(dict(itens=achados), ensure_ascii=False).encode("utf-8")

    return atender
