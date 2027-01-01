from time import sleep

from scripts.fabrica import estado
from scripts.fabrica.porteiro import da_pr

TRAVADA = {"do-not-merge", estado.PESSOA, "agent:chief"}
OCUPADA = (estado.ESTADOS - {estado.BLOQUEIO}) | TRAVADA
SEM_RESPOSTA = "UNKNOWN"
VEZES, SEGUNDOS = 5, 4


def etiquetas(pr):
    return {item["name"] for item in pr["labels"]}


def impedimento(pr, detalhe, ramo, repo):
    if motivo := da_pr({"pull_request": pr, "repository": {"default_branch": ramo}}, repo):
        return motivo
    if pr.get("draft"):
        return "a PR está em rascunho"
    if pr["head"]["ref"] == ramo or detalhe["headRefOid"] != pr["head"]["sha"]:
        return "o ramo é a própria principal ou o head mudou na leitura"
    if travas := etiquetas(pr) & OCUPADA - ({estado.PESSOA} if detalhe.get("espera_sim") else set()):
        return f"a PR está ocupada ou travada ({', '.join(sorted(travas))})"
    situacao = detalhe["mergeStateStatus"]
    if situacao != "DIRTY":
        return f"sem conflito confirmado pelo GitHub ({situacao})"
    return None


def sem_resposta(cliente, numero):
    pr, detalhe = cliente.ler(numero)
    livre = not impedimento(pr, dict(detalhe, mergeStateStatus="DIRTY"), cliente.ramo, cliente.repo)
    return livre and detalhe["mergeStateStatus"] == SEM_RESPOSTA


def ler_com_calma(cliente, numero, folego):
    while folego and sem_resposta(cliente, numero):
        sleep(folego.pop())
    return cliente.ler(numero)


def novo_folego():
    return [SEGUNDOS] * VEZES
