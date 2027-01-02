import logging

from scripts.fabrica import destravar, estado, liberacao, recibo, tentativas
from scripts.fabrica import diagnostico as d
from scripts.fabrica import repo_de_trabalho as rt
from scripts.freios.github_api import ErroDoGitHub

ENTROU, ABERTA, FECHOU = "entrou", "aberta", "fechou"


def situacao(cliente, numero, *, so_pr=False):
    try:
        item = cliente.pedir("GET", f"issues/{numero}")
        if "pull_request" not in item:
            if so_pr:
                return None
            if item["state"] == "open":
                return ENTROU if liberacao.so_falta_a_prova(cliente, item) else ABERTA
            return FECHOU if item.get("state_reason") == "not_planned" else ENTROU
        pr = cliente.pedir("GET", f"pulls/{numero}")
    except ErroDoGitHub as erro:
        logging.warning("#%s não foi lida: %s", numero, erro)
        return None
    if so_pr and pr["base"]["ref"] != pr["base"]["repo"]["default_branch"]:
        return None
    if pr["merged"]:
        return ENTROU
    return ABERTA if pr["state"] == "open" else FECHOU


def possivel(cliente, parada, numero, *, so_pr):
    return numero not in (None, parada.numero) and situacao(cliente, numero, so_pr=so_pr) in (ENTROU, ABERTA)


def aguardar(contexto, tentativa, numero, contado):
    solta = tentativa._replace(achado=tentativa.achado._replace(travada=False))
    marca = f"<!-- fabrica:espera #{numero} -->"
    texto = f"{marca}\n{contado} Saio da vez e volto quando o #{numero} entrar."
    destravar.gravar(contexto, solta, texto, contexto.agora)


def atrasada(contexto, parada):
    base = contexto.cliente.pedir("GET", f"pulls/{parada.numero}")["base"]["ref"]
    return contexto.cliente.pedir("GET", f"compare/{parada.head}...{base}")["ahead_by"] > 0


def voltar(contexto, alvo, numero, instrucao):
    parada, tentativa = alvo
    if parada.head != tentativa.head:
        return destravar.soltar(contexto, parada)
    achado = tentativa.achado._replace(travada=False)
    if parada.head and atrasada(contexto, parada):
        achado = d.Diagnostico(d.RAMO_ATRASADO, "ramo-atrasado", "")
    nova = tentativas.Tentativa(parada.numero, tentativa.head, achado, tentativa.execucao)
    texto = f"O #{numero} entrou na main; retomo."
    destravar.gravar(contexto, nova, f"{texto}\n\n{instrucao}", contexto.agora)
    rota = f"actions/runs/{tentativa.execucao.partition(':')[0]}"
    execucao = rt.cliente_da_fabrica(contexto.cliente).pedir("GET", rota)
    return destravar.retomar(contexto, parada, nova, execucao)


def pendente(cliente, numero):
    parada = destravar.ler_parada(cliente, numero, estado.ATIVA)
    if not parada:
        return None
    comentario, tentativa = destravar.ultimo(numero, cliente.todas(f"issues/{numero}/comments"))
    achada = tentativa and recibo.MARCA_DA_ESPERA.search(comentario["body"])
    if not achada or destravar.retomada(cliente, numero, comentario):
        return None
    return parada, tentativa, int(achada[1])


def conferir(contexto, numero, cabecalho):
    achada = pendente(contexto.cliente, numero)
    if not achada:
        return False
    parada, tentativa, alvo = achada
    dela = situacao(contexto.cliente, alvo)
    if dela == ENTROU:
        voltar(contexto, (parada, tentativa), alvo, f"{cabecalho}O #{alvo} entrou na main com o que faltava.")
    if dela != FECHOU:
        return True
    parou = tentativa._replace(achado=tentativa.achado._replace(travada=True))
    texto = f"O #{alvo} fechou sem entrar; vai ao diagnóstico."
    destravar.gravar(contexto, parou, texto, contexto.agora)
    return False
