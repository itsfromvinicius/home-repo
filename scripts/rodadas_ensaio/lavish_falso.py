import json
import os
import secrets

ARQUIVO = "superficie-privada.json"


def publicar(pasta, cartoes):
    chave = secrets.token_hex(16)
    pagina = dict(link="http://lavish.falso.invalid/session/" + chave, cartoes=cartoes)
    caminho = os.path.join(pasta, ARQUIVO)
    with open(os.open(caminho, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump(pagina, f, ensure_ascii=False)
