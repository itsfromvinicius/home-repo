import json
import os
import re
import sys
from pathlib import Path

from scripts.fabrica import estado, porteiro
from scripts.fabrica import repo_de_trabalho as rt
from scripts.freios.github_api import Cliente

ETIQUETA = {"agent-review.yml": "agent:review", "agent-implement-pr.yml": "agent:implement"}


def cru(ambiente):
    return json.loads(Path(ambiente["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))


def disparado(evento):
    return "pull_request" not in evento and "issue" not in evento and bool(evento.get("inputs"))


def etiqueta(evento):
    return ETIQUETA[evento["workflow"].split("/")[-1]]


def montar(evento, cliente):
    entradas = evento["inputs"]
    if not re.fullmatch(r"[1-9][0-9]*", entradas["numero"]) or not re.fullmatch(r"[0-9a-f]{40}", entradas["head"]):
        raise SystemExit("número ou SHA inválido no disparo")
    pr = cliente.pedir("GET", f"pulls/{entradas['numero']}")
    fixa = dict(
        pr,
        draft=entradas.get("rascunho") == "true",
        head=dict(pr["head"], sha=entradas["head"]),
        base=dict(pr["base"], ref=evento["repository"]["default_branch"]),
    )
    return {**evento, "action": "labeled", "pull_request": fixa, "label": {"name": etiqueta(evento)}}


def ler(ambiente, cliente=None):
    evento = cru(ambiente)
    if not disparado(evento):
        return evento
    return montar(evento, cliente or Cliente(com_token(ambiente)))


def com_token(ambiente):
    return {**ambiente, "GITHUB_TOKEN": ambiente.get("GITHUB_TOKEN") or ambiente.get("GH_TOKEN", "")}


def quem_pediu(cliente, evento):
    marca = evento["label"]["name"]
    for item in reversed(cliente.todas(f"issues/{evento['pull_request']['number']}/events")):
        if item["event"] in ("labeled", "unlabeled") and item["label"]["name"] == marca:
            return item["actor"] if item["event"] == "labeled" else None
    return None


def com_quem_pediu(ambiente):
    evento = ler(ambiente)
    if not disparado(cru(ambiente)):
        return evento
    pessoa = quem_pediu(Cliente(com_token(ambiente)), evento)
    if not pessoa:
        raise SystemExit("a etiqueta deste disparo saiu")
    return {**evento, "sender": pessoa}


def recusa(evento, pr, repositorio):
    entradas = evento["inputs"]
    if motivo := porteiro.da_pr({"pull_request": pr, "repository": evento["repository"]}, repositorio):
        return motivo
    lidos = {
        "head": pr["head"]["sha"],
        "ramo": pr["head"]["ref"],
        "autor": pr["user"]["login"],
        "rascunho": str(bool(pr["draft"])).lower(),
    }
    if errados := [nome for nome, valor in lidos.items() if entradas.get(nome) != valor]:
        return f"o disparo não bate com a PR: {', '.join(errados)}"
    presentes = {item["name"] for item in pr["labels"]} & estado.ESTADOS
    return None if presentes == {etiqueta(evento)} else "a etiqueta do pedido saiu ou outro trabalho assumiu"


def conferir(ambiente):
    evento = cru(ambiente)
    if not disparado(evento):
        raise SystemExit("disparo sem PR")
    montar(evento, cliente := Cliente(ambiente))
    pr = cliente.pedir("GET", f"pulls/{evento['inputs']['numero']}")
    if motivo := recusa(evento, pr, cliente.repositorio):
        print(f"::notice::Disparo sem efeito: {motivo}.")
        return
    with open(ambiente["GITHUB_OUTPUT"], "a", encoding="utf-8") as saida:
        saida.write("segue=sim\n")


if __name__ == "__main__":
    sys.exit(conferir(dict(rt.entrar(os.environ))))
