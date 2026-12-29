import json
import os
import time
from pathlib import Path

from scripts.fabrica import entrega, porteiro
from scripts.freios.github_api import Cliente


def vinculo(cliente, pr):
    ramo = porteiro.RAMO.fullmatch(pr["head"]["ref"])
    if not ramo:
        return None
    numero = ramo[1]
    url = f"https://github.com/{cliente.repositorio}/issues/{numero}"
    corpo = pr["body"]
    if f"Closes {url}" in corpo.splitlines():
        if entrega.vinculo(corpo, pr["head"]["sha"]) != "Closes":
            return "invalido", numero
        return "integral", numero
    return "referencia", numero


def recibo(cliente, antes, pr, tentativas=1):
    head = antes["head"]["sha"]
    if pr["head"]["sha"] != head or pr["head"]["ref"] != antes["head"]["ref"] or pr["body"] != antes["body"]:
        return "PR mudou; resultado não confirmado"
    commit = pr.get("merge_commit_sha")
    if not pr.get("merged") or not commit:
        return "integração não confirmada"
    resultado = f"PR #{pr['number']} head {head} integrada em {commit}"
    alvo = vinculo(cliente, pr)
    if not alvo or alvo[0] != "integral":
        return resultado + "; sem fechamento solicitado pela Fábrica"
    numero = alvo[1]
    for tentativa in range(tentativas):
        if tentativa:
            time.sleep(5)
        eventos = cliente.todas(f"issues/{numero}/events")
        ultimo = next((e for e in reversed(eventos) if e["event"] in ("closed", "reopened")), {})
        if ultimo.get("event") == "closed" and ultimo.get("commit_id") == commit:
            return resultado + f"; issue #{numero} fechada por esse commit"
    return resultado + f"; fechamento da issue #{numero} não confirmado"


def confirmar(cliente, evento):
    antes = evento["pull_request"]
    pr = cliente.pedir("GET", f"pulls/{antes['number']}")
    return recibo(cliente, antes, pr, tentativas=3)


if __name__ == "__main__":
    print(
        confirmar(
            Cliente(os.environ),
            json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text()),
        )
    )
