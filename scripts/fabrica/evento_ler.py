import hashlib
import http.client
import json
import os
import re
import stat
import sys
import time
from datetime import datetime
from pathlib import Path

from scripts.fabrica import entrega, ler_issue, porteiro

ANTERIOR = 40863462985
DONO = 48294278
ROTULO = 13647591224
LIMITE = 2_000_000


def consultar(sufixo):
    conexao = http.client.HTTPSConnection("api.github.com", timeout=3)
    try:
        conexao.request("GET", "/" + ler_issue.ROTA + sufixo, headers={"User-Agent": "home-repo-leitura"})
        resposta = conexao.getresponse()
        if resposta.status != 200 or 'rel="next"' in resposta.getheader("Link", ""):
            raise entrega.Recusa
        bruto = resposta.read(LIMITE + 1)
        if len(bruto) > LIMITE:
            raise entrega.Recusa
        return json.loads(bruto)
    finally:
        conexao.close()


def pedir(sufixo, fim):
    if time.time() >= fim:
        raise entrega.Recusa
    return consultar(sufixo)


def ultimo(fim):
    eventos = pedir("/events?per_page=100", fim)
    return next(
        (e for e in reversed(eventos) if (e.get("label") or {}).get("name") == ler_issue.ETIQUETA),
        None,
    )


def elegivel(evento):
    if not evento or evento.get("event") != "labeled":
        return False
    if type(evento.get("id")) is not int or evento["id"] <= ANTERIOR:
        return False
    return evento["actor"]["id"] == DONO and evento["label"]["name"] == ler_issue.ETIQUETA


def ler(evento, fim):
    issue = pedir("", fim)
    if issue["url"] != f"https://api.github.com/{ler_issue.ROTA}" or issue["number"] != ler_issue.NUMERO:
        raise entrega.Recusa
    if issue["user"]["id"] != DONO or porteiro.da_issue({"issue": issue}):
        raise entrega.Recusa
    agentes = [(item["id"], item["name"]) for item in issue["labels"] if item["name"].startswith("agent:")]
    if agentes != [(ROTULO, ler_issue.ETIQUETA)]:
        raise entrega.Recusa
    dados = {
        "repositorio": ler_issue.CASA,
        "numero": ler_issue.NUMERO,
        "evento": evento["id"],
        "etiquetou": evento["actor"]["id"],
        "autor": issue["user"]["id"],
        "titulo": issue["title"],
        "corpo": issue["body"],
    }
    pedido = ler_issue.preparar(dados, evento["id"])
    if ultimo(fim) != evento:
        raise entrega.Recusa
    return {
        "sha256": hashlib.sha256(pedido.encode()).hexdigest(),
        "criterios": len(re.findall(r"^[-*] \[ \]", dados["corpo"], re.M)),
    }


def gravar(arquivo, dados):
    arquivo.write(json.dumps(dados) + "\n")
    arquivo.flush()
    os.fsync(arquivo.fileno())


def reservar(pasta):
    caminho = pasta / "fim.jsonl"
    try:
        fd = os.open(caminho, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        return None
    return os.fdopen(fd, "w", encoding="utf-8")


def consumir(pasta, evento, fim):
    if not elegivel(evento):
        return
    arquivo = reservar(pasta)
    if arquivo is None:
        return
    with arquivo:
        recibo = {"numero": ler_issue.NUMERO, "evento": evento["id"]}
        gravar(arquivo, {**recibo, "estado": "reservado"})
        diretorio = os.open(pasta, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(diretorio)
        finally:
            os.close(diretorio)
        resultado = ler(evento, fim)
        gravar(arquivo, {**recibo, "estado": "lido", **resultado})


def janela(pasta):
    info = pasta.lstat()
    if info.st_uid != os.getuid() or info.st_mode != stat.S_IFDIR | 0o700:
        raise entrega.Recusa
    fd = os.open(pasta / f"{ANTERIOR}.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as arquivo:
        info = os.fstat(fd)
        if info.st_uid != os.getuid() or info.st_mode != stat.S_IFREG | 0o600 or info.st_nlink != 1:
            raise entrega.Recusa
        anterior = json.loads(arquivo.read(4097))
    if anterior["numero"] != ler_issue.NUMERO or anterior["evento"] != ANTERIOR:
        raise entrega.Recusa
    inicio, fim = anterior["inicio"], anterior["fim"]
    if type(inicio) is not int or type(fim) is not int or not 0 < inicio < fim:
        raise entrega.Recusa
    return inicio, fim


def expirar(pasta):
    arquivo = reservar(pasta)
    if arquivo:
        with arquivo:
            gravar(arquivo, {"numero": ler_issue.NUMERO, "estado": "expirado"})


def rodada(pasta):
    if os.path.lexists(pasta / "fim.jsonl"):
        return
    inicio, fim = janela(pasta)
    agora = time.time()
    if agora >= fim:
        return expirar(pasta)
    if agora < inicio:
        return
    evento = ultimo(fim)
    if time.time() >= fim:
        return expirar(pasta)
    if elegivel(evento) and inicio <= datetime.fromisoformat(evento["created_at"]).timestamp() < fim:
        consumir(pasta, evento, fim)


if __name__ == "__main__":
    try:
        rodada(Path(sys.argv[1]))
    except (OSError, KeyError, TypeError, ValueError, http.client.HTTPException, entrega.Recusa):
        sys.exit(1)
