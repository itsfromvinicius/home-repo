import re
from urllib.parse import quote, unquote

from scripts.fabrica import destravar, estado, investigacao, tentativas
from scripts.fabrica import diagnostico as d

ETIQUETA = "fabrica:main-quebrada"
MARCA = re.compile(r"<!-- fabrica:main-quebrada execucao=([0-9]+) chave=(\S+) -->")
TESTE_NA_MAIN = "teste-na-principal"
ULTIMA = "actions/workflows/freios.yml/runs?branch=main&event=push&status=completed&per_page=1"


def em_tratamento(issue):
    return issue["state"] == "open" and any(marca["name"] in estado.ESTADOS for marca in issue["labels"])


def registrada(cliente, execucao, chave):
    for issue in investigacao.com_etiqueta(cliente, ETIQUETA):
        marca = MARCA.fullmatch((issue.get("body") or "").partition("\n")[0].strip())
        if marca and (marca[1] == execucao or (em_tratamento(issue) and unquote(marca[2]) == chave)):
            return issue
    return None


def vigiar(contexto):
    cliente = contexto.cliente
    runs = cliente.pedir("GET", ULTIMA)["workflow_runs"]
    if not runs or runs[0]["conclusion"] != "failure":
        return None
    execucao, vez = str(runs[0]["id"]), runs[0]["run_attempt"]
    achado = d.diagnosticar(d.ler(execucao, vez))
    if not achado.chave.startswith(TESTE_NA_MAIN):
        return None
    if issue := registrada(cliente, execucao, achado.chave):
        if issue["state"] == "open" and not issue["comments"]:
            anotar(contexto, issue["number"], achado, f"{execucao}:{vez}")
        return None
    if investigacao.ja_existe(cliente, achado.chave, so_abertos=True):
        return None
    return registrar(contexto, achado, f"{execucao}:{vez}")


def em_texto(contexto, achado, execucao):
    url = f"https://github.com/{contexto.cliente.repositorio}/actions/runs/{execucao}"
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
