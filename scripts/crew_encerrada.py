import os
import re

Fail = None
crew = None

ENCERRADA = "ended"
ESPERAS_PELO_AGENTE = 4
SEM_PAINEL = re.compile(r"not[ _]found", re.I)
NADA = "nada foi digitado"


def como_retomar(meta):
    if meta.get("host") or crew.module("crew_agy").eh_agy(meta.get("model", "")):
        return "veja a branch, feche com `python scripts/crew.py close %s` e abra outro worker" % meta["name"]
    return "retome com `python scripts/crew.py retomar %s`" % meta["name"]


def do_painel(painel):
    return next((meta for meta in crew.workers() if meta.get("pane") == painel), None)


def ler_painel(painel):
    try:
        resposta = crew.herdr("pane", "pane", "get", painel)
    except Fail as e:
        if e.step != "ssh" and SEM_PAINEL.search(e.error):
            return None
        raise Fail("painel", "não consegui ler o painel %s, %s: %s" % (painel, NADA, e.error)) from e
    info = resposta.get("result", {}).get("pane") if isinstance(resposta, dict) else None
    if not isinstance(info, dict) or "pane_id" not in info:
        raise Fail("painel", "não consegui ler o painel %s, %s: resposta ilegível do Herdr" % (painel, NADA))
    return info


def pi_no_painel(painel):
    for tentativa in range(ESPERAS_PELO_AGENTE):
        if tentativa:
            crew.time.sleep(1)
        info = ler_painel(painel)
        if info is None:
            return False
        if info.get("agent"):
            return info["agent"] == "pi"
    return False


def exigir_pi(passo, painel, recusa):
    meta = do_painel(painel)
    if meta and not meta.get("host"):
        visto = crew.file_state(meta["state_file"])
        if visto.get("state") == "gone" or crew.module("crew_causa").morto(visto):
            raise Fail(passo, "%s; %s" % (recusa, como_retomar(meta)))
    if not pi_no_painel(painel):
        raise Fail(passo, "; ".join([recusa] + ([como_retomar(meta)] if meta else [])))


def ver_o_painel(meta, estado):
    dentro = os.environ.get("HERDR_ENV") == "1" or os.environ.get("CREW_HERDR_SESSION") or meta.get("host")
    if not meta.get("pane") or not dentro:
        return estado, {}
    info = crew.pane_info(meta["pane"])
    return ("gone", {}) if info is None else (estado, info)


def agente_de(info):
    return info.get("agent") if isinstance(info.get("agent"), str) else None


def cru(meta):
    estado = crew.file_state(meta.get("state_file", "")).get("state", "starting")
    if estado == "gone":
        return estado, None
    estado, info = ver_o_painel(meta, estado)
    return estado, agente_de(info)


def sem_pi(meta, estado, info):
    lido = "pane_id" in info
    if estado == "gone":
        return lido and not agente_de(info)
    if estado not in ("idle", "working"):
        return False
    visto = crew.file_state(meta.get("state_file", ""))
    if not meta.get("host") and crew.module("crew_causa").morto(visto):
        return True
    if lido:
        return not agente_de(info)
    antes = crew.file_state(os.path.join(crew.STATE, meta["name"], "watch.json"))
    return antes.get("state") == ENCERRADA


def vista(meta):
    estado = crew.file_state(meta.get("state_file", "")).get("state", "starting")
    estado, info = ver_o_painel(meta, estado)
    if not crew.module("crew_agy").eh_agy(meta.get("model", "")) and sem_pi(meta, estado, info):
        estado = ENCERRADA
    return estado, agente_de(info)
