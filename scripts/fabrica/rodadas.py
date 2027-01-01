from urllib.parse import quote

from scripts.freios.execucao_da_pr import da_proposta

POR_PAGINA = 100


def historico(fluxo, ramo):
    return f"actions/workflows/{fluxo}/runs?branch={quote(ramo)}&event=pull_request&per_page={POR_PAGINA}"


def pela_principal(fluxo, desde=None):
    rota = f"actions/workflows/{fluxo}/runs?branch=main&event=workflow_dispatch&per_page={POR_PAGINA}"
    return f"{rota}&created={quote(f'>={desde}', safe='')}" if desde else rota


def lotes(cliente, caminho):
    pagina = 1
    while True:
        lote = cliente.pedir("GET", f"{caminho}&page={pagina}")["workflow_runs"]
        yield lote
        if len(lote) < POR_PAGINA:
            return
        pagina += 1


def do_numero(execucoes, numero):
    for uma in map(da_proposta, execucoes):
        if any(pr["number"] == numero for pr in uma.get("pull_requests") or []):
            yield uma


def despachadas(cliente, fluxo, pr, lidas=()):
    vistas = {uma.get("id") for uma in lidas}
    for lote in lotes(cliente, pela_principal(fluxo, pr.get("created_at"))):
        yield from (uma for uma in do_numero(lote, pr["number"]) if uma.get("id") not in vistas)


def todas(cliente, fluxo, pr):
    lidas = []
    for lote in lotes(cliente, historico(fluxo, pr["head"]["ref"])):
        lidas += lote
        yield from lote
    yield from despachadas(cliente, fluxo, pr, lidas)
