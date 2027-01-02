import os
import sys
import urllib.request
from datetime import UTC, datetime

from scripts.fabrica import destravar, espera_fluxo, estado, recibo
from scripts.fabrica import diagnostico as d
from scripts.fabrica import repo_de_trabalho as rt
from scripts.freios.github_api import Cliente


def baixar(cliente, job):
    raiz = f"{cliente.base}/repos/{rt.da_fabrica(cliente.repositorio)}"
    pedido = urllib.request.Request(f"{raiz}/actions/jobs/{job}/logs")
    pedido.add_unredirected_header("Authorization", f"Bearer {cliente.token}")
    with urllib.request.urlopen(pedido, timeout=60) as resposta:
        return resposta.read().decode("utf-8", "replace")


def dos_passos(log, passos):
    janelas = [(p["started_at"][:19], p["completed_at"][:19]) for p in passos]
    dentro = False
    for linha in log.splitlines():
        hora = linha.lstrip("﻿")[:19]
        if len(hora) == 19 and hora[:2] == "20" and hora[10] == "T":
            dentro = any(inicio <= hora <= fim for inicio, fim in janelas)
        if dentro:
            yield linha


def registro(cliente, execucao, vez):
    rota = f"actions/runs/{execucao}/attempts/{vez}/jobs?per_page=100"
    jobs = rt.cliente_da_fabrica(cliente).pedir("GET", rota)["jobs"]
    linhas = []
    for job in jobs:
        falhos = [passo for passo in job["steps"] if passo["conclusion"] == "failure"]
        if falhos and job["status"] == "completed":
            try:
                log = baixar(cliente, job["id"])
            except OSError as erro:
                print(f"::warning::sem o log do job {job['id']}: {erro}")
                continue
            linhas += (f"{job['name']}\t\t{linha}" for linha in dos_passos(log, falhos))
    return "\n".join(linhas)


def main(numero, ambiente):
    bot = ambiente["BOT_TOKEN"]
    cliente = Cliente({**ambiente, "GITHUB_TOKEN": bot})
    escrita = Cliente({**ambiente, "GITHUB_TOKEN": ambiente["GH_TOKEN"]})
    os.environ["GH_TOKEN"] = bot
    parada = destravar.ler_parada(cliente, numero, estado.ATIVA)
    if not parada:
        raise SystemExit(f"#{numero}: não está só em trabalho")
    execucao = rt.cliente_da_fabrica(cliente).pedir("GET", f"actions/runs/{ambiente['GITHUB_RUN_ID']}")
    execucao["run_attempt"] = int(ambiente["GITHUB_RUN_ATTEMPT"])
    alvo = execucao["id"], execucao["run_attempt"]
    achado = d.diagnosticar(d.ler(*alvo, registro=lambda: registro(cliente, *alvo)))
    if achado.chave == d.FLUXO_RECUSADO and espera_fluxo.perguntar(cliente, escrita, parada, execucao):
        return
    if ambiente.get("FABRICA_DESTRAVA") not in recibo.AGE:
        raise SystemExit("destrava desligada")
    contexto = destravar.Contexto(cliente, escrita, ambiente, datetime.now(UTC))
    if not destravar.decidir(contexto, parada, execucao, achado):
        raise SystemExit("ensaio; fica o bloqueio")


if __name__ == "__main__":
    main(int(sys.argv[1]), dict(os.environ))
