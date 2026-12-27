import contextlib
import datetime
import json
import os
import re
import secrets
import time
from pathlib import Path

Fail = None
crew = None

PASSO = "entregas"


def arquivo():
    return Path("~/video-dados/links-do-dono/pedidos.jsonl").expanduser()


def ler():
    caminho = str(arquivo())
    return crew.jsonl_entries(caminho, crew.jsonl_lines(caminho))[0]


def estados(linhas):
    return {p["id"]: p for p in linhas if p.get("tipo") == "estado"}


def responsaveis(p):
    return re.split(r"[,\s]+", p.get("quem") or "")


def abertos(nome):
    return [p for p in estados(ler()).values() if p["estado"] not in ("feito", "recado") and nome in responsaveis(p)]


def trancar(trava):
    limite = time.monotonic() + 10
    while not crew.module("crew_fila").tentar_travar(trava):
        if time.monotonic() > limite:
            raise Fail(PASSO, "a página está com os pedidos trancados")
        time.sleep(0.05)


def gravar(novas):
    if novas:
        with open(arquivo(), "a", encoding="utf-8", opener=lambda c, m: os.open(c, m, 0o600)) as f:
            f.write("".join(json.dumps(p, ensure_ascii=False) + "\n" for p in novas))


@contextlib.contextmanager
def atualizar():
    try:
        with arquivo().with_name(".sync-trava").open("a+b") as trava:
            trancar(trava)
            novas = []
            yield novas
            gravar(novas)
    except OSError as e:
        raise Fail(PASSO, "não atualizei os pedidos do dono: %s" % e) from e


def agora():
    return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=-3))).isoformat(timespec="seconds")


def devolver(nome):
    if not arquivo().exists() or not nome:
        return
    with atualizar() as novas:
        for p in abertos(nome):
            equipe = ["chief", *(q for q in responsaveis(p) if q and q not in (nome, "chief"))]
            novas.append(dict(p, hora=agora(), quem=", ".join(equipe)))
    if novas:
        ids = ", ".join(p["id"] for p in novas)
        crew.module("crew_chefes").escrever(
            "chief", "[time] Voltaram de %s para você os pedidos abertos: %s." % (nome, ids)
        )


def conferir_origem(ident):
    if ident.startswith("m-"):
        crew.module("crew_chefes").fala_do_dono(ident)
    elif ident not in crew.file_state(arquivo().with_name("terminal.json")).get("ditos", {}):
        raise Fail(PASSO, "não achei a fala %s no terminal nem na página" % ident)


def conferir_quem(quem):
    chefes = crew.module("crew_chefes")
    if quem == "chief" or quem in chefes.FRENTES:
        return
    crew.module("crew_fila_abrir").conferir_cancelamento(quem)
    frota = crew.module("crew_frota")
    if not re.fullmatch(r"[\w-]+", quem) or not (frota.na_vps(quem) or frota.onde_esta(quem)):
        raise Fail(PASSO, "responsável ausente ou fechado: %s; use chief até repassar" % quem)


def registrar_fala(a):
    crew.module("crew_chefes").so_o_superior()
    conferir_origem(a.id)
    with atualizar() as novas:
        linhas = ler()
        principal = estados(linhas).get(a.id)
        if principal and (principal["estado"] != "andando" or principal.get("quem") != a.entrega[0][0]):
            raise Fail(PASSO, "a primeira entrega já tem outro estado ou responsável")
        if any(p.get("de") == a.id for p in linhas):
            raise Fail(PASSO, "%s já foi separado; confira os pedidos existentes" % a.id)
        ids = []
        for quem, texto in a.entrega:
            conferir_quem(quem)
            if not texto.strip():
                raise Fail(PASSO, "falta dizer o resultado")
            ident = "n-" + secrets.token_hex(4) if ids else a.id
            if ids:
                novas.append(dict(tipo="novo", id=ident, texto=texto, de=a.id, hora=agora()))
            else:
                novas.append(dict(tipo="resumo", id=ident, texto=texto, hora=agora()))
            if ids or not principal:
                novas.append(dict(tipo="estado", id=ident, estado="andando", nota=texto, quem=quem, hora=agora()))
            ids.append(ident)
    return dict(ok=True, pedidos=ids)


def registrar(acoes):
    p = acoes.add_parser(PASSO, help="um responsável por resultado da mesma fala")
    p.add_argument("id", help="id do terminal ou da página")
    p.add_argument("--entrega", nargs=2, action="append", required=True, metavar=("QUEM", "RESULTADO"))
    p.set_defaults(fn=registrar_fala)
