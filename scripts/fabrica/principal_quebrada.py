import re
from urllib.parse import quote, unquote

from scripts.fabrica import destravar, estado, investigacao, tentativas
from scripts.fabrica import diagnostico as d

ETIQUETA = "fabrica:main-quebrada"
MARCA = re.compile(r"<!-- fabrica:main-quebrada execucao=([0-9]+) chave=(\S+) -->")
TESTE_NA_MAIN = "teste-na-principal"
ULTIMA = "actions/workflows/freios.yml/runs?branch=main&event=push&status=completed&per_page=1"


def ja_registrada(cliente, execucao, chave):
    for issue in cliente.todas(f"issues?state=all&labels={quote(ETIQUETA)}"):
        marca = MARCA.fullmatch((issue.get("body") or "").partition("\n")[0].strip())
        if marca and (marca[1] == execucao or (issue["state"] == "open" and unquote(marca[2]) == chave)):
            return True
    return False


def vigiar(contexto):
    cliente = contexto.cliente
    runs = cliente.pedir("GET", ULTIMA)["workflow_runs"]
    if not runs or runs[0]["conclusion"] != "failure":
        return None
    execucao, vez = str(runs[0]["id"]), runs[0]["run_attempt"]
    achado = d.diagnosticar(d.ler(execucao, vez))
    if not achado.chave.startswith(TESTE_NA_MAIN):
        return None
    if ja_registrada(cliente, execucao, achado.chave) or investigacao.ja_existe(cliente, achado.chave):
        return None
    return registrar(contexto, achado, f"{execucao}:{vez}")


def registrar(contexto, achado, identidade):
    execucao = identidade.partition(":")[0]
    marca = f"<!-- fabrica:main-quebrada execucao={execucao} chave={quote(achado.chave)} -->"
    url = f"https://github.com/{contexto.cliente.repositorio}/actions/runs/{execucao}"
    texto = f"Os freios da main falharam nesta [execução]({url}) (`{achado.chave}`)."
    pedido = {"title": "Teste quebrado na main", "body": f"{marca}\n{texto}", "labels": [ETIQUETA, estado.ATIVA]}
    numero = contexto.escrita.pedir("POST", "issues", pedido)["number"]
    parou = tentativas.Tentativa(numero, "", achado._replace(travada=True), identidade)
    destravar.gravar(contexto, parou, f"{texto} Espera o diagnóstico automático.", contexto.agora)
    return numero
