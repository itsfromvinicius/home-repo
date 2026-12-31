import re

from scripts.freios.graves import grave
from scripts.freios.registro_texto import linhas_que_valem, valores_de, valores_distintos

COMPLETA, DEPOIS = "completa", "depois"
FLUXO = ".github/workflows/agent-review.yml"
PASSOS = {"Factory proof: complete": COMPLETA, "Factory proof: after merge": DEPOIS}
DA_PROPRIA_PR = (".github/workflows/", ".github/actions/")
REVISOR = re.compile(r"agent-review \(execução ([0-9]+)\)")


def execucao_citada(registros, head):
    for registro in reversed(registros):
        campos = [linha.texto for linha in linhas_que_valem(registro)]
        if valores_distintos(campos, "Head") != [head.lower()] or not valores_de(campos, "Veredito"):
            continue
        for revisor in valores_de(campos, "Revisor"):
            if achado := REVISOR.fullmatch(revisor):
                return achado[1]
    return None


def da_revisao(execucao, numero, head):
    propostas = [(str(pr["number"]), pr["base"]["ref"]) for pr in execucao.get("pull_requests") or []]
    esperado = (FLUXO, "pull_request", head)
    lido = tuple(execucao.get(campo) for campo in ("path", "event", "head_sha"))
    return lido == esperado and (str(numero), "main") in propostas


def marcada(jobs):
    publicados = [job for job in jobs if job["name"] == "publish" and job["conclusion"] == "success"]
    passos = [passo for job in publicados for passo in job.get("steps") or []]
    feitos = {PASSOS[p["name"]] for p in passos if p["name"] in PASSOS and p["conclusion"] == "success"}
    return feitos.pop() if len(feitos) == 1 else None


def ler(cliente, numero, dados):
    nomes = [nome.lower() for nome in dados["arquivos"]]
    if not grave(nomes) or any(nome.startswith(DA_PROPRIA_PR) for nome in nomes):
        return None
    execucao = execucao_citada(dados["registros"], dados["head"])
    if not execucao or not da_revisao(cliente.pedir("GET", f"actions/runs/{execucao}"), numero, dados["head"]):
        return None
    return marcada(cliente.pedir("GET", f"actions/runs/{execucao}/jobs?per_page=100")["jobs"])
