from scripts.fabrica import estado, porteiro, rodadas

FLUXOS = {"agent:review": "agent-review.yml", "agent:implement": "agent-implement-pr.yml"}
ATUALIZACOES = "actions/workflows/agent-update-branch.yml/runs?per_page=100"
NAO_TOCAR = {"do-not-merge", "agent:chief"}


def nomes(item):
    return {marca["name"] for marca in item.get("labels") or []}


def pedido_preso(item):
    estados = nomes(item) & estado.ESTADOS
    pedidos = estados & FLUXOS.keys()
    if "pull_request" not in item or nomes(item) & NAO_TOCAR:
        return None
    return pedidos.pop() if len(pedidos) == 1 and estados == {estado.ATIVA, *pedidos} else None


def alguem_trabalha(cliente, pr, pedido):
    atualizacoes = cliente.pedir("GET", ATUALIZACOES)["workflow_runs"]
    execucoes = [*atualizacoes, *rodadas.todas(cliente, FLUXOS[pedido], pr)]
    return any(execucao["status"] != "completed" for execucao in execucoes)


def acertar(contexto, item):
    pedido = pedido_preso(item)
    if not pedido:
        return
    cliente, numero = contexto.cliente, item["number"]
    pr = cliente.pedir("GET", f"pulls/{numero}")
    if pr["draft"] or porteiro.da_pr({"pull_request": pr, "repository": pr["base"]["repo"]}, cliente.repositorio):
        return
    if alguem_trabalha(cliente, pr, pedido) or nomes(cliente.pedir("GET", f"issues/{numero}")) != nomes(item):
        return
    escrever = estado.por_api(contexto.escrita.pedir, numero)
    escrever(False, estado.ATIVA)
    escrever(False, pedido)
    escrever(True, pedido)
