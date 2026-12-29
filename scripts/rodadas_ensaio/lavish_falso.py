import json
import os
import secrets

ARQUIVO = "superficie-privada.json"


def link_de(caminho):
    if not os.path.exists(caminho):
        return "http://lavish.falso.invalid/session/" + secrets.token_hex(16)
    with open(caminho, encoding="utf-8") as f:
        return json.load(f)["link"]


def publicar(pasta, cartoes):
    caminho = os.path.join(pasta, ARQUIVO)
    pagina = dict(link=link_de(caminho), cartoes=cartoes)
    with open(os.open(caminho, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump(pagina, f, ensure_ascii=False)
