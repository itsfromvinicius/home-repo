import os
import re
import subprocess
import sys
import time
from typing import NamedTuple

from scripts.fabrica import entrada, estado, fila, porteiro
from scripts.freios.github_api import Cliente, ErroDoGitHub

SONDA = "agent:quota-probe"
FIM = "cota: três tentativas sem disponibilidade."
ESPERAS = (3600, 5 * 3600, 24 * 3600)
RECIBO = re.compile(r"<!-- factory:cota (" + "|".join(estado.ETAPAS) + r") (\d{1,12}) (\d{1,12}) ([1-3]) -->")


def recibo(comentarios, autor, etapa):
    for comentario in reversed(comentarios):
        if comentario["user"]["id"] != autor:
            continue
        marca = RECIBO.search(comentario["body"])
        if marca and marca[1] == etapa:
            return tuple(map(int, marca.groups()[1:]))
    return None


class Relogio(NamedTuple):
    agora: int
    autor: int


class Recusa(NamedTuple):
    etapa: str
    reset: int
    url: str


def aviso(anterior, recusa, agora):
    etapa, reset, url = recusa
    inicio, _, usadas = anterior or (agora, 0, 0)
    if usadas >= len(ESPERAS):
        motivo = f"{FIM} O chief deve conferir a renovação antes de retomar."
        return estado.BLOQUEIO, f"{motivo} [Execução]({url}) {entrada.AVISO}"
    volta = reset if agora < reset <= agora + 8 * 86400 else inicio + ESPERAS[usadas]
    marca = f"<!-- factory:cota {etapa} {inicio} {volta} {usadas + 1} -->"
    texto = f"Sem cota do modelo. Voltei à fila para tentativa {usadas + 1}/3. [Execução]({url})"
    return etapa + "-queued", f"{texto} {marca} {entrada.AVISO}"


def esperar(cliente, numero, recusa, relogio):
    rota = f"issues/{numero}"
    atual = fila.etiquetas(cliente.pedir("GET", rota))
    if atual & estado.ESTADOS != {estado.ATIVA}:
        raise SystemExit("a reserva não está mais ativa")
    anterior = recibo(cliente.todas(rota + "/comments"), relogio.autor, recusa.etapa) if SONDA in atual else None
    destino, texto = aviso(anterior, recusa, relogio.agora)
    cliente.pedir("POST", rota + "/comments", {"body": texto})
    estado.via_api(cliente.pedir, numero, atual, destino)


def aguardando(cliente, numeros, autor):
    for n in numeros:
        rota = f"issues/{n}"
        item = cliente.pedir("GET", rota)
        marcas = fila.etiquetas(item)
        fila_atual = marcas & estado.ESTADOS
        if not fila_atual:
            continue
        if len(fila_atual) != 1 or not fila_atual <= estado.PEDIDOS - estado.ETAPAS:
            return
        etapa = next(iter(fila_atual)).removesuffix("-queued")
        dados = recibo(cliente.todas(rota + "/comments"), autor, etapa)
        if dados and item["state"] == "open":
            inicio, volta, tentativa = dados
            yield volta, -tentativa, inicio, n, etapa, item


def execucoes(cliente, etapa, desde=None):
    for run in do_fluxo(cliente, estado.FLUXO, desde):
        if run["display_title"].startswith(etapa + " #"):
            yield run
    try:
        yield from do_fluxo(cliente, f"agent-{etapa.split(':')[1]}.yml", desde)
    except ErroDoGitHub as erro:
        if "respondeu 404 " not in str(erro):
            raise


def do_fluxo(cliente, fluxo, desde):
    caminho = f"actions/workflows/{fluxo}/runs?event=issues&per_page=100"
    pagina = 1
    while True:
        lote = cliente.pedir("GET", f"{caminho}&page={pagina}")["workflow_runs"]
        yield from lote
        if not desde or len(lote) < 100 or lote[-1]["created_at"] < desde:
            return
        pagina += 1


def ocupada(cliente, etapa):
    return any(run["status"] != "completed" for run in execucoes(cliente, etapa))


def retomar(cliente, escrita, numeros, relogio):
    agora, autor = relogio
    pendentes = list(aguardando(cliente, numeros, autor))
    if not pendentes or max(p[0] for p in pendentes) > agora:
        return
    for _, _, _, n, etapa, item in sorted(pendentes, key=lambda p: p[1:4]):
        if entrada.permissao_por_id(cliente.repositorio, item["user"]) not in entrada.PERMISSOES:
            continue
        if ocupada(cliente, etapa) or not entrada.livre(cliente.repositorio, n):
            continue
        marcas = fila.etiquetas(item)
        if SONDA not in marcas:
            escrita.pedir("POST", f"issues/{n}/labels", {"labels": [SONDA]})
        estado.via_api(escrita.pedir, n, marcas, etapa)
        return


def esgotada(cliente, n, autor):
    for comentario in reversed(cliente.todas(f"issues/{n}/comments")):
        if comentario["user"]["id"] != autor:
            continue
        texto = comentario["body"]
        if texto.startswith(FIM) and entrada.AVISO in texto:
            return True
        if RECIBO.search(texto):
            return False
    return True


def terminou(cliente, n, etapa):
    eventos = cliente.todas(f"issues/{n}/events")
    inicios = [e["created_at"] for e in eventos if e.get("event") == "labeled" and e["label"]["name"] == etapa]
    if not inicios:
        return False
    rodadas = list(execucoes(cliente, etapa, inicios[-1]))
    if any(r["status"] != "completed" for r in rodadas):
        return False
    return any(
        r["display_title"] == f"{etapa} #{n}" and r["created_at"] >= inicios[-1] and r["conclusion"] != "skipped"
        for r in rodadas
    )


def manter_pedido(cliente, escrita, item, autor):
    n = item["number"]
    marcas = fila.etiquetas(item)
    etapa = next(iter(marcas & estado.ETAPAS))
    espera = etapa + "-queued"
    if (marcas & estado.ESTADOS) - {etapa, espera} or not terminou(cliente, n, etapa):
        return True
    if not recibo(cliente.todas(f"issues/{n}/comments"), autor, etapa):
        return True
    atual = cliente.pedir("GET", f"issues/{n}")
    if fila.etiquetas(atual) != marcas:
        return True
    if atual["state"] == "closed":
        return False
    estado.via_api(escrita.pedir, n, marcas, espera)
    return True


def manter(cliente, escrita, item, autor):
    estados = fila.etiquetas(item) & estado.ESTADOS
    if estados & estado.ETAPAS:
        return manter_pedido(cliente, escrita, item, autor)
    if estados == {estado.BLOQUEIO}:
        return esgotada(cliente, item["number"], autor)
    return bool(estados - {estado.PESSOA, "agent:implement"})


def selecionar(cliente, escrita, sondas, autor):
    restantes = set(sondas)
    for n in sondas:
        rota = f"issues/{n}"
        item = cliente.pedir("GET", rota)
        if manter(cliente, escrita, item, autor):
            continue
        if SONDA in fila.etiquetas(item):
            escrita.pedir("DELETE", f"{rota}/labels/{SONDA}")
        restantes.remove(n)
    return restantes


def promover(env):
    cliente = Cliente(env)
    sondas = fila.issues_com(cliente, SONDA, incluir_fechadas=True)
    fila_atual = {n for marca in estado.ETAPAS for n in fila.issues_com(cliente, marca + "-queued")}
    if not sondas and not fila_atual:
        return
    teto = porteiro.numero_do_teto(env.get("FABRICA_TETO"))
    if entrada.execucoes_de_hoje(cliente.repositorio, True, teto) >= teto:
        return
    escrita = Cliente({**env, "GITHUB_TOKEN": env["FILA_PAT"]})
    autor = int(subprocess.check_output(["gh", "api", "user", "--jq", ".id"], env={**env, "GH_TOKEN": env["FILA_PAT"]}))
    numeros = selecionar(cliente, escrita, sondas, autor) or fila_atual
    retomar(cliente, escrita, numeros, Relogio(int(time.time()), autor))


if __name__ == "__main__":
    if sys.argv[1] == "promover":
        promover(os.environ)
    else:
        esperar(
            Cliente(os.environ),
            int(sys.argv[1]),
            Recusa(os.environ["ETAPA"], int(sys.argv[2]), os.environ["RUN_URL"]),
            Relogio(int(time.time()), int(estado.gh("api", "user", "--jq", ".id"))),
        )
