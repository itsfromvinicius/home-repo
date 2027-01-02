import re

from scripts.freios.execucao_da_pr import cliente_da_fabrica, da_proposta
from scripts.freios.graves import grave
from scripts.freios.registro_texto import linhas_que_valem, valores_de, valores_distintos

COMPLETA, DEPOIS = "completa", "depois"
EMAIL_DA_FABRICA = "48294278+itsfromvinicius@users.noreply.github.com"
FLUXO = ".github/workflows/agent-review.yml"
PASSOS = {"Factory proof: complete": COMPLETA, "Factory proof: after merge": DEPOIS}
DA_PROPRIA_PR = (".github/workflows/", ".github/actions/")
CONSERTO = ".github/workflows/agent-implement-pr.yml"
JUNCAO = ".github/workflows/agent-update-branch.yml"
ORIGENS = {"agent-review": FLUXO, "conserto conferido": CONSERTO, "junção da Fábrica": JUNCAO}
REVISOR = re.compile(rf"({'|'.join(ORIGENS)}) \(execução ([0-9]+)\)")


def execucao_citada(registros, head):
    for registro in reversed(registros):
        campos = [linha.texto for linha in linhas_que_valem(registro)]
        if valores_distintos(campos, "Head") != [head.lower()] or not valores_de(campos, "Veredito"):
            continue
        for revisor in valores_de(campos, "Revisor"):
            if achado := REVISOR.fullmatch(revisor):
                return achado[2], ORIGENS[achado[1]]
    return None, False


def da_pr(execucao, numero):
    propostas = [(str(pr["number"]), pr["base"]["ref"]) for pr in execucao.get("pull_requests") or []]
    return execucao.get("event") == "pull_request" and (str(numero), "main") in propostas


def marcada(jobs):
    publicados = [job for job in jobs if job["name"] == "publish" and job["conclusion"] == "success"]
    passos = [passo for job in publicados for passo in job.get("steps") or []]
    feitos = {PASSOS[p["name"]] for p in passos if p["name"] in PASSOS and p["conclusion"] == "success"}
    return feitos.pop() if len(feitos) == 1 else None


def selada(jobs, head):
    return any(job["name"] == f"Factory fix {head}" and job["conclusion"] == "success" for job in jobs)


def rodou_da_principal(execucao):
    return (execucao.get("event"), execucao.get("head_branch")) == ("workflow_dispatch", "main")


def da_juncao(cliente, execucao, lida, selo):
    if not rodou_da_principal(lida):
        return None
    jobs = cliente.pedir("GET", f"actions/runs/{execucao}/jobs?per_page=100")["jobs"]
    passos = [passo for job in jobs if job["name"] == "publish" for passo in job.get("steps") or []]
    feitos = {passo["name"] for passo in passos if passo["conclusion"] == "success"}
    return next((prova for prova in (COMPLETA, DEPOIS) if f"{selo} {prova}" in feitos), None)


def ler(cliente, numero, dados):
    nomes = [nome.lower() for nome in dados["arquivos"]]
    if not grave(nomes):
        return None
    execucao, fluxo = execucao_citada(dados["registros"], dados["head"])
    fabrica = cliente_da_fabrica(cliente)
    original = fabrica.pedir("GET", f"actions/runs/{execucao}") if execucao else {}
    if any(nome.startswith(DA_PROPRIA_PR) for nome in nomes) and not rodou_da_principal(original):
        return None
    lida = da_proposta(original)
    if lida.get("path") != fluxo:
        return None
    if fluxo == JUNCAO:
        return da_juncao(fabrica, execucao, lida, f"Factory merge #{numero} {dados['head']}")
    if not da_pr(lida, numero):
        return None
    conserto = fluxo == CONSERTO
    lida_no_head = conserto or lida.get("head_sha") == dados["head"]
    if not lida_no_head and not so_o_revisor_andou(cliente, lida.get("head_sha"), dados):
        return None
    jobs = fabrica.pedir("GET", f"actions/runs/{execucao}/jobs?per_page=100")["jobs"]
    if conserto:
        return COMPLETA if selada(jobs, dados["head"]) else None
    return marcada(jobs)


def da_fabrica(commit):
    return all(commit["commit"][quem]["email"] == EMAIL_DA_FABRICA for quem in ("author", "committer"))


def so_o_revisor_andou(cliente, inicial, dados):
    head = dados["head"]
    citado = f"- Commit do revisor: {head}"
    if not any(citado in registro.splitlines() for registro in dados["registros"]):
        return False
    lida = cliente.pedir("GET", f"compare/{inicial}...{head}")
    commits = lida["commits"]
    inteira = lida["status"] == "ahead" and 0 < len(commits) == lida["total_commits"]
    return inteira and all(map(da_fabrica, commits))
