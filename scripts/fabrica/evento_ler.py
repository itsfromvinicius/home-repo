import hashlib
import http.client
import json
import os
import re
import stat
import sys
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


def ultimo():
    eventos = consultar("/events?per_page=100")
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


def ler(evento):
    issue = consultar("")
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
    if ultimo() != evento:
        raise entrega.Recusa
    return {
        "sha256": hashlib.sha256(pedido.encode()).hexdigest(),
        "criterios": len(re.findall(r"^[-*] \[ \]", dados["corpo"], re.M)),
    }


def gravar(arquivo, dados):
    arquivo.write(json.dumps(dados) + "\n")
    arquivo.flush()
    os.fsync(arquivo.fileno())


def reservar(pasta, numero):
    caminho = pasta / f"{numero}.jsonl"
    try:
        fd = os.open(caminho, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        return None
    return os.fdopen(fd, "w", encoding="utf-8")


def consumir(pasta, evento):
    if not elegivel(evento):
        return
    arquivo = reservar(pasta, evento["id"])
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
        resultado = ler(evento)
        gravar(arquivo, {**recibo, "estado": "lido", **resultado})


def rodada(pasta):
    info = pasta.lstat()
    if info.st_uid != os.getuid() or info.st_mode != stat.S_IFDIR | 0o700:
        raise entrega.Recusa
    anterior = json.loads((pasta / f"{ANTERIOR}.json").read_bytes())
    if anterior["numero"] != ler_issue.NUMERO or anterior["evento"] != ANTERIOR:
        raise entrega.Recusa
    consumir(pasta, ultimo())


if __name__ == "__main__":
    try:
        rodada(Path(sys.argv[1]))
    except (OSError, KeyError, TypeError, ValueError, http.client.HTTPException, entrega.Recusa):
        sys.exit(1)
