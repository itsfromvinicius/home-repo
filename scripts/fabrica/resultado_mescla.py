from scripts.fabrica import entrega, porteiro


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


def recibo(vez, antes):
    cliente = vez.cliente
    pr = cliente.pedir("GET", f"pulls/{vez.numero}")
    if pr["head"]["sha"] != vez.head or pr["head"]["ref"] != antes["head"]["ref"] or pr["body"] != vez.estado.corpo:
        return "PR mudou; resultado não confirmado"
    commit = pr.get("merge_commit_sha")
    if not pr.get("merged") or not commit:
        return "integração não confirmada"
    resultado = f"PR #{vez.numero} head {vez.head} integrada em {commit}"
    alvo = vinculo(cliente, pr)
    if not alvo or alvo[0] != "integral":
        return resultado + "; sem fechamento solicitado pela Fábrica"
    numero = alvo[1]
    eventos = cliente.todas(f"issues/{numero}/events")
    ultimo = next((e for e in reversed(eventos) if e["event"] in ("closed", "reopened")), {})
    if ultimo.get("event") == "closed" and ultimo.get("commit_id") == commit:
        return resultado + f"; issue #{numero} fechada por esse commit"
    return resultado + f"; fechamento da issue #{numero} não confirmado"
