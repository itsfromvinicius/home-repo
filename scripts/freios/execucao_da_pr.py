import re

TITULO = re.compile(r"(agent:review|agent:implement) #([1-9][0-9]*) ([0-9a-f]{40})")


def titulo(etiqueta, numero, head):
    return f"{etiqueta} #{numero} {head}"


def lido(texto):
    achado = TITULO.fullmatch(texto or "")
    return (achado[1], int(achado[2]), achado[3]) if achado else None


def da_proposta(execucao):
    if execucao.get("event") != "workflow_dispatch" or execucao.get("head_branch") != "main":
        return execucao
    dados = lido(execucao.get("display_title"))
    if not dados:
        return execucao
    _, numero, head = dados
    propostas = [{"number": numero, "base": {"ref": "main"}}]
    return {**execucao, "event": "pull_request", "head_sha": head, "pull_requests": propostas}
