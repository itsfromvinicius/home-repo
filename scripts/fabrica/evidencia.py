import json
import re
import time

from scripts.fabrica import falha
from scripts.fabrica.comum import Recusa, gh, texto
from scripts.fabrica.porta import sem_a_evidencia

SUITE, PARTE = "freios.yml", re.compile(r"Testes \(\d de \d\)")
RODARAM = re.compile(r"(?m)^Ran (\d+) tests? in ")
PAUSA_S, ESPERA_S = 20, 40 * 60


def bloco(head, corrida, quantos):
    fim = "passaram" if corrida["conclusion"] == "success" else "reprovaram"
    return f"\n\n<!-- fabrica:testes -->\nTestes do CI em `{head}`: {quantos}, {fim}. [Execução]({corrida['html_url']})"


def quantos(repo, corrida):
    partes = [
        um for um in gh(f"repos/{repo}/actions/runs/{corrida}/jobs?per_page=100")["jobs"] if PARTE.fullmatch(um["name"])
    ]
    contas = [RODARAM.findall(falha.HORA.sub("", texto(f"repos/{repo}/actions/jobs/{um['id']}/logs"))) for um in partes]
    return sum(int(conta[-1]) for conta in contas if conta)


def esperar_a_suite(repo, head):
    fim = time.monotonic() + ESPERA_S
    while True:
        achadas = gh(f"repos/{repo}/actions/workflows/{SUITE}/runs?event=pull_request&head_sha={head}")["workflow_runs"]
        if achadas and achadas[0]["status"] == "completed":
            return achadas[0]
        if time.monotonic() > fim:
            raise Recusa("passou do tempo esperando a suíte")
        time.sleep(PAUSA_S)


def escrever(ambiente):
    repo, head = ambiente["GITHUB_REPOSITORY"], ambiente["HEAD"]
    corrida = esperar_a_suite(repo, head)
    novo = bloco(head, corrida, quantos(repo, corrida["id"]))
    pr = gh(f"repos/{repo}/pulls/{ambiente['NUMERO']}")
    if pr["head"]["sha"] != head:
        raise Recusa("a PR andou; a evidência deste commit não serve mais")
    corpo = sem_a_evidencia(pr["body"]) + novo
    gh(
        f"repos/{repo}/pulls/{ambiente['NUMERO']}",
        "--method",
        "PATCH",
        "--input",
        "-",
        entrada=json.dumps({"body": corpo}),
    )
