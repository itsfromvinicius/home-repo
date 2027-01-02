import re
from urllib.parse import quote, unquote

from scripts.fabrica import destravar, estado, investigacao, tentativas
from scripts.fabrica import diagnostico as d

ETIQUETA = "fabrica:main-quebrada"
MARCA = re.compile(r"<!-- fabrica:main-quebrada execucao=([0-9]+) chave=(\S+) -->")
TESTE_NA_MAIN = "teste-na-principal"
RODADAS = "actions/workflows/freios.yml/runs?branch=main&event={}&status=completed&per_page=1"
ULTIMA = RODADAS.format("push")
DIARIA = RODADAS.format("schedule")
SEM_PRAZO = f"{TESTE_NA_MAIN}: prazo de "
INTERROMPIDOS = ("cancelled", "timed_out")


def em_tratamento(issue):
    return issue["state"] == "open" and any(marca["name"] in estado.ABERTOS for marca in issue["labels"])


def fechada_depois(issue, criada):
    return issue["state"] == "closed" and criada < (issue.get("closed_at") or "")


def mesma_rodada(marca, rodada, chave):
    if marca[1] != str(rodada["id"]):
        return False
    dela = unquote(marca[2])
    return dela == chave or not (dela.startswith(SEM_PRAZO) or chave.startswith(SEM_PRAZO))


def registrada(cliente, rodada, chave):
    criada = rodada.get("created_at") or ""
    for issue in investigacao.com_etiqueta(cliente, ETIQUETA):
        marca = MARCA.fullmatch((issue.get("body") or "").partition("\n")[0].strip())
        if not marca:
            continue
        cobre = em_tratamento(issue) or fechada_depois(issue, criada)
        if mesma_rodada(marca, rodada, chave) or (cobre and unquote(marca[2]) == chave):
            return issue
    return None


def vigiar(contexto):
    for ultima in (ULTIMA, DIARIA):
        if numero := conferir(contexto, ultima):
            return numero
    return None


def sem_prazo(cliente, execucao, vez):
    jobs = cliente.pedir("GET", f"actions/runs/{execucao}/attempts/{vez}/jobs?per_page=100")["jobs"]
    for job in jobs:
        if job["conclusion"] in INTERROMPIDOS:
            avisos = cliente.pedir("GET", f"check-runs/{job['id']}/annotations")
            if any(re.search(d.PRAZO_DO_JOB, aviso["message"]) for aviso in avisos):
                yield job["name"]


def estouro(nomes):
    tipos = sorted({re.sub(r" \(\d+ de \d+\)$", "", nome) for nome in nomes})
    return d.Diagnostico(d.DEFEITO, SEM_PRAZO + ", ".join(tipos), ", ".join(nomes))


def achados(cliente, rodada, diaria):
    conclusao, execucao, vez = rodada["conclusion"], str(rodada["id"]), rodada["run_attempt"]
    estourados = []
    if diaria and conclusao in ("failure", *INTERROMPIDOS):
        estourados = list(sem_prazo(cliente, execucao, vez))
    if conclusao == "failure":
        lida = d.ler(execucao, vez)
        quebra = d.diagnosticar(lida._replace(avisos=()) if estourados else lida)
        if quebra.chave.startswith(TESTE_NA_MAIN):
            yield quebra
    if estourados:
        yield estouro(estourados)


def conferir(contexto, ultima):
    runs = contexto.cliente.pedir("GET", ultima)["workflow_runs"]
    if not runs:
        return None
    for achado in achados(contexto.cliente, runs[0], ultima == DIARIA):
        if numero := levar(contexto, runs[0], achado):
            return numero
    return None


def levar(contexto, rodada, achado):
    cliente, identidade = contexto.cliente, f"{rodada['id']}:{rodada['run_attempt']}"
    if issue := registrada(cliente, rodada, achado.chave):
        if issue["state"] == "open" and not issue["comments"]:
            anotar(contexto, issue["number"], achado, identidade)
        return None
    if investigacao.a_caminho(cliente, achado.chave):
        return None
    return registrar(contexto, achado, identidade)


def em_texto(contexto, achado, execucao):
    url = f"https://github.com/{contexto.cliente.repositorio}/actions/runs/{execucao}"
    if achado.chave.startswith(SEM_PRAZO):
        jobs = f", nos jobs: {achado.evidencia}" if achado.evidencia else ""
        return f"A rodada diária da main estourou o prazo nesta [execução]({url}){jobs} (`{achado.chave}`)."
    return f"Os freios da main falharam nesta [execução]({url}) (`{achado.chave}`)."


def registrar(contexto, achado, identidade):
    execucao = identidade.partition(":")[0]
    marca = f"<!-- fabrica:main-quebrada execucao={execucao} chave={quote(achado.chave)} -->"
    corpo = f"{marca}\n{em_texto(contexto, achado, execucao)}"
    pedido = {"title": "Teste quebrado na main", "body": corpo, "labels": [ETIQUETA, estado.ATIVA]}
    numero = contexto.escrita.pedir("POST", "issues", pedido)["number"]
    anotar(contexto, numero, achado, identidade)
    return numero


def anotar(contexto, numero, achado, identidade):
    texto = em_texto(contexto, achado, identidade.partition(":")[0])
    parou = tentativas.Tentativa(numero, "", achado._replace(travada=True), identidade)
    destravar.gravar(contexto, parou, f"{texto} Espera o diagnóstico automático.", contexto.agora)
