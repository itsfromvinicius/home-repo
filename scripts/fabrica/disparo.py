import os
import sys

from scripts.fabrica import estado, porteiro, rodadas
from scripts.fabrica import repo_de_trabalho as rt
from scripts.fabrica.pedido_da_pr import ETIQUETA
from scripts.freios.github_api import Cliente, ErroDoGitHub

FLUXO = {marca: fluxo for fluxo, marca in ETIQUETA.items()}
TENTATIVAS = 3


def pedido(pr, repositorio, ligadas=tuple(FLUXO)):
    marcas = {item["name"] for item in pr["labels"]} & estado.ESTADOS
    if len(marcas) != 1 or not marcas <= set(ligadas):
        return None
    fora = porteiro.da_pr({"pull_request": pr, "repository": pr["base"]["repo"]}, repositorio)
    return None if fora else marcas.pop()


def desde_quando(cliente, numero, marca):
    for item in reversed(cliente.todas(f"issues/{numero}/events")):
        if item["event"] in ("labeled", "unlabeled") and item["label"]["name"] == marca:
            return item["created_at"] if item["event"] == "labeled" else None
    return None


def falta_disparar(cliente, pr, marca):
    desde = desde_quando(cliente, pr["number"], marca)
    if not desde:
        return False
    tentativas = 0
    for uma in rodadas.todas(rt.cliente_da_fabrica(cliente), FLUXO[marca], pr):
        if uma["status"] != "completed":
            return False
        tentativas += uma["event"] == "pull_request" and uma["created_at"] >= desde and uma["conclusion"] != "skipped"
    if tentativas >= TENTATIVAS:
        print(f"::warning::#{pr['number']}: {marca} não começou em {TENTATIVAS} disparos; confira com o chief")
        return False
    return True


def disparar(cliente, pr, marca):
    entradas = {
        "numero": str(pr["number"]),
        "head": pr["head"]["sha"],
        "ramo": pr["head"]["ref"],
        "autor": pr["user"]["login"],
        "rascunho": str(bool(pr["draft"])).lower(),
    }
    rota = f"actions/workflows/{FLUXO[marca]}/dispatches"
    rt.cliente_da_fabrica(cliente).pedir("POST", rota, {"ref": "main", "inputs": entradas})
    print(f"#{pr['number']}: {marca} disparado em {pr['head']['sha']}")


def varrer(cliente, ligadas=tuple(FLUXO)):
    falhas = 0
    for aberta in cliente.todas("pulls"):
        if not pedido(aberta, cliente.repositorio, ligadas):
            continue
        try:
            pr = cliente.pedir("GET", f"pulls/{aberta['number']}")
            marca = pedido(pr, cliente.repositorio, ligadas)
            if marca and falta_disparar(cliente, pr, marca):
                disparar(cliente, pr, marca)
        except (ErroDoGitHub, OSError) as erro:
            falhas += 1
            print(f"::warning::#{aberta['number']}: não disparei ({erro}); a etiqueta fica e a próxima varredura tenta")
    return falhas


def main(ambiente):
    if not ambiente.get("FABRICA_AMBIENTE"):
        return print("FABRICA_AMBIENTE vazia: vale o gatilho da própria PR")
    conserta = ambiente.get("FABRICA_REVISAO") == porteiro.LIGADA
    return 1 if varrer(Cliente(ambiente), tuple(FLUXO) if conserta else ("agent:review",)) else 0


if __name__ == "__main__":
    sys.exit(main(dict(rt.entrar(os.environ))))
