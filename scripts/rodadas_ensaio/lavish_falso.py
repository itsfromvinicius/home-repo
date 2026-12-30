import json
import os
import secrets

ARQUIVO = "superficie-privada.json"


def ler(caminho):
    if not os.path.exists(caminho):
        return {}
    with open(caminho, encoding="utf-8") as f:
        return json.load(f)


def publicar(pasta, issue, cartoes):
    caminho = os.path.join(pasta, ARQUIVO)
    paginas = ler(caminho)
    nova = dict(link="http://lavish.falso.invalid/session/" + secrets.token_hex(16))
    paginas[str(issue)] = dict(paginas.get(str(issue), nova), cartoes=cartoes)
    provisorio = caminho + ".novo"
    with open(os.open(provisorio, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump(paginas, f, ensure_ascii=False)
    os.replace(provisorio, caminho)
