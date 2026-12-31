import json
import time
from pathlib import Path

PASTA = Path.home() / "video-dados/posts-recados"
PARADO = 300


def chave(post, nota):
    return f"nota|{post['id']}|{nota.get('uid') or nota['quando']}"


def _recibos(estado):
    try:
        return json.loads((estado / "recibos.json").read_text(encoding="utf-8"))["entregues"]
    except (OSError, ValueError, KeyError):
        return {}


def ligado(estado):
    try:
        return time.time() - (estado / "recibos.json").stat().st_mtime < PARADO
    except OSError:
        return False


def avisar_ou_deixar(servidor, aviso):
    if not aviso or (servidor.recados and ligado(servidor.recados)):
        return True
    return servidor.avisar(aviso)


def com_recebidos(dados, estado):
    recibos = _recibos(estado) if estado else {}
    for post in dados["posts"]:
        locais = [nota for nota in post["comentarios"] if nota.get("alvo") != "barra"]
        post["recebido"] = bool(locais) and chave(post, locais[-1]) in recibos
    return dados
