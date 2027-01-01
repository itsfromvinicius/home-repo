import re

from scripts.fabrica.pedido_da_pr import ETIQUETA
from scripts.freios.execucao_da_pr import lido

FLUXO = ".github/workflows/agent-sino.yml"
ACOES = ("opened", "ready_for_review", "converted_to_draft", "synchronize", "labeled", "edited", "unlabeled")
TITULO = re.compile(rf"({'|'.join(ACOES)}) #([1-9][0-9]*) ([0-9a-f]{{40}}|-) (.*)")


def da_casa(cliente, numero):
    pr = cliente.pedir("GET", f"pulls/{numero}")
    return pr if (pr["head"].get("repo") or {}).get("full_name") == cliente.repositorio else None


def disparada(cliente, env):
    dados = lido(env.get("TITULO"))
    if not dados or env["BRANCH"] != "main":
        return None
    pr = da_casa(cliente, dados[1])
    return pr and {**env, "BRANCH": pr["head"]["ref"], "HEAD_SHA": dados[2]}


def traduzir(cliente, env):
    fluxo = env.get("FLUXO", "").partition("@")[0]
    if fluxo.split("/")[-1] in ETIQUETA and env.get("EVENTO") == "workflow_dispatch":
        return disparada(cliente, env)
    if fluxo != FLUXO:
        return env
    toque = TITULO.fullmatch(env.get("TITULO", ""))
    if not toque:
        return None
    acao, numero, antes, etiqueta = toque.groups()
    pr = da_casa(cliente, numero)
    if not pr or pr["head"]["ref"] != env["BRANCH"]:
        return None
    return {**env, "ACAO": acao, "PR": numero, "ANTES": antes, "ETIQUETA": etiqueta}
