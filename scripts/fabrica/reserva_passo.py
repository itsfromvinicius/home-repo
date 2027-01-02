import logging
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from scripts.freios.github_api import Cliente, ErroDoGitHub

ROTA = "actions/variables"
MODO = "FABRICA_VPS"
LIGADA = "ligada"


def terminou(cliente, reserva, agora):
    dono = reserva["value"].split(":")[0]
    if dono == "vps":
        return agora - datetime.fromisoformat(reserva["created_at"]) > timedelta(minutes=2)
    return dono.isdecimal() and cliente.pedir("GET", f"actions/runs/{dono}")["status"] == "completed"


def criar(cliente, nome, dono):
    try:
        cliente.pedir("POST", ROTA, {"name": nome, "value": dono})
        return True
    except ErroDoGitHub as erro:
        if not any(f"respondeu {codigo} " in str(erro) for codigo in (409, 422)):
            raise
        return False


def sobrou(cliente, rota):
    try:
        anterior = cliente.pedir("GET", rota)
    except ErroDoGitHub as erro:
        if "respondeu 404 " not in str(erro):
            raise
        return False
    return terminou(cliente, anterior, datetime.now(timezone.utc))


@contextmanager
def reservar(cliente, numero, head, *, agenda=None):
    nome = f"PASSO_{int(numero)}_{head.upper()}"
    rota = f"{ROTA}/{nome}"
    dono = f"{agenda or 'vps'}:{uuid4().hex}"
    livre = criar(cliente, nome, dono)
    if not livre and agenda and sobrou(cliente, rota):
        cliente.pedir("DELETE", rota)
        livre = criar(cliente, nome, dono)
    if not livre:
        yield False
        return
    try:
        yield True
    finally:
        cliente.pedir("DELETE", rota)


def agenda(env, seguir):
    if env.get(MODO) != LIGADA:
        return seguir()
    cliente = Cliente(dict(env, GITHUB_TOKEN=env["RESERVA_PAT"]))
    with reservar(cliente, env["PR"], env["HEAD_SHA"], agenda=env["GITHUB_RUN_ID"]) as livre:
        if livre:
            return seguir()
    logging.info("#%s: passo reservado", env["PR"])
