import os
import subprocess
import sys
from datetime import datetime

from scripts.fabrica import atualiza_aviso, atualiza_pr, estado, fila, pedido_da_pr, porteiro
from scripts.fabrica import repo_de_trabalho as rt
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
    inicio = rt.cliente_da_fabrica(cliente).pedir("GET", f"actions/runs/{env['GITHUB_RUN_ID']}")["created_at"]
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
    if env["PEDIDO"] == estado.ATUALIZAR:
        anterior = atualiza_aviso.bloqueio_a_devolver(cliente.todas(f"issues/{numero}/comments"))
        if atualiza_aviso.devolver_bloqueio(estado.gh, pr, anterior):
            print(f"#{numero}: um commit mais novo substituiu a atualização; o bloqueio anterior volta")
            return True
    for nome in sorted(nossas):
        escrever(False, nome)
    print(f"#{numero}: um commit mais novo substituiu a execução cancelada")
    return True


def bloquear(env, tipo, numero):
    if env["PEDIDO"] != estado.ATUALIZAR:
        estado.main(tipo, str(numero), estado.BLOQUEIO)
        return
    marcas = [{"name": nome} for nome in estado.ler(estado.gh, tipo, str(numero))]
    pr = {"number": numero, "labels": marcas}
    estado.na_pr(estado.gh, pr, estado.BLOQUEIO, motivo=atualiza_aviso.FALHA.motivo)


def frear_atualizacao(cliente, env, numero):
    marcas = {marca["name"] for marca in cliente.pedir("GET", f"issues/{numero}")["labels"]}
    if marcas & {estado.ATUALIZAR, fila.ESPERA}:
        return
    recibo = atualiza_pr.marca(env["HEAD_SHA"], env["GITHUB_SHA"])
    corpo = f"{recibo}\nA atualização parou neste commit. A Fábrica tenta de novo quando a main andar."
    cliente.pedir("POST", f"issues/{numero}/comments", {"body": corpo})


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
        return
    if not classificar(env, numero):
        bloquear(env, tipo, numero)
    if env["PEDIDO"] == estado.ATUALIZAR and estado.ATIVA in atuais:
        frear_atualizacao(cliente, env, numero)


def do_evento(env, evento):
    alvo = evento.get("issue") or evento["pull_request"]
    head = alvo.get("head", {}).get("sha", "")
    return {**env, "NUMERO": str(alvo["number"]), "PEDIDO": evento["label"]["name"], "HEAD_SHA": head}


def main(env):
    if not env.get("PEDIDO"):
        env = do_evento(env, pedido_da_pr.ler(env))
    corrigir(Cliente({**env, "GITHUB_TOKEN": env["BOT_TOKEN"]}), env)


if __name__ == "__main__":
    main(dict(rt.entrar(os.environ)))
