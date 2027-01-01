import os
import subprocess
import sys
from datetime import datetime

from scripts.fabrica import estado, pedido_da_pr, porteiro
from scripts.freios.github_api import Cliente


def classificar(env, numero):
    comando = [sys.executable, "-m", "scripts.fabrica.na_hora", str(numero)]
    try:
        return subprocess.run(comando, env=dict(env), timeout=200).returncode == 0
    except (OSError, subprocess.TimeoutExpired) as erro:
        print(f"::warning::O classificador não respondeu: {erro}")
        return False


def pedido_nosso(cliente, env, numero):
    marcados = [
        evento
        for evento in cliente.todas(f"issues/{numero}/events")
        if evento["event"] == "labeled" and evento["label"]["name"] == env["PEDIDO"]
    ]
    inicio = cliente.pedir("GET", f"actions/runs/{env['GITHUB_RUN_ID']}")["created_at"]
    return bool(marcados) and datetime.fromisoformat(marcados[-1]["created_at"]) <= datetime.fromisoformat(inicio)


def substituida(env, pr):
    return env.get("CANCELADA") == "true" and bool(env.get("HEAD_SHA")) and pr["head"]["sha"] != env["HEAD_SHA"]


def marcas_desta_execucao(cliente, env, numero, atuais):
    nossas = atuais & {estado.ATIVA}
    if env["PEDIDO"] in atuais and (nossas or pedido_nosso(cliente, env, numero)):
        nossas |= {env["PEDIDO"]}
    return nossas


def encerrada_sem_repetir(cliente, env, nossas, escrever):
    numero = env["NUMERO"]
    pr = cliente.pedir("GET", f"pulls/{numero}")
    if motivo := porteiro.da_pr({"pull_request": pr, "repository": pr["base"]["repo"]}, cliente.repositorio):
        print(f"#{numero}: {motivo}")
        return True
    if not substituida(env, pr):
        return False
    for nome in sorted(nossas):
        escrever(False, nome)
    print(f"#{numero}: um commit mais novo substituiu a execução cancelada")
    return True


def corrigir(cliente, env):
    numero = int(env["NUMERO"])
    item = cliente.pedir("GET", f"issues/{numero}")
    atuais = {marca["name"] for marca in item["labels"]}
    nossas = marcas_desta_execucao(cliente, env, numero, atuais)
    if item["state"] != "open" or not nossas:
        print(f"#{numero}: nada desta execução a corrigir")
        return
    tipo = "pr" if "pull_request" in item else "issue"
    escrever = estado.editar(estado.gh, tipo, numero)
    if tipo == "pr" and encerrada_sem_repetir(cliente, env, nossas, escrever):
        return
    if estado.trocar(atuais, estado.ATIVA, escrever) != estado.ATIVA:
        print(f"#{numero}: a parada anterior fica")
    elif not classificar(env, numero):
        estado.main(tipo, str(numero), estado.BLOQUEIO)


def do_evento(env, evento):
    alvo = evento.get("issue") or evento["pull_request"]
    head = alvo.get("head", {}).get("sha", "")
    return {**env, "NUMERO": str(alvo["number"]), "PEDIDO": evento["label"]["name"], "HEAD_SHA": head}


def main(env):
    if not env.get("PEDIDO"):
        env = do_evento(env, pedido_da_pr.ler(env))
    corrigir(Cliente({**env, "GITHUB_TOKEN": env["BOT_TOKEN"]}), env)


if __name__ == "__main__":
    main(dict(os.environ))
