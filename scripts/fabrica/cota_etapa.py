import os
import re
import subprocess
import sys
import time
from typing import NamedTuple

from scripts.fabrica import entrada, estado, fila, porteiro
from scripts.freios.github_api import Cliente

SONDA = "agent:quota-probe"
ESPERAS = (3600, 5 * 3600, 24 * 3600)
RECIBO = re.compile(r"<!-- factory:cota (agent:research|agent:explore) (\d{1,12}) (\d{1,12}) ([1-3]) -->")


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
        motivo = "cota: três tentativas sem disponibilidade. O chief deve conferir a renovação antes de retomar."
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


def ocupada(cliente, etapa):
    nome = etapa.split(":")[1]
    caminho = f"actions/workflows/agent-{nome}.yml/runs?event=issues&per_page=100"
    return any(run["status"] != "completed" for run in cliente.pedir("GET", caminho)["workflow_runs"])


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


def promover(env):
    cliente = Cliente(env)
    sondas = fila.issues_com(cliente, SONDA)
    numeros = sondas or {n for marca in estado.ETAPAS for n in fila.issues_com(cliente, marca + "-queued")}
    if not numeros:
        return
    teto = porteiro.numero_do_teto(env.get("FABRICA_TETO"))
    if entrada.execucoes_de_hoje(cliente.repositorio, True) >= teto:
        return
    escrita = Cliente({**env, "GITHUB_TOKEN": env["FILA_PAT"]})
    autor = int(subprocess.check_output(["gh", "api", "user", "--jq", ".id"], env={**env, "GH_TOKEN": env["FILA_PAT"]}))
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
