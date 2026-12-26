import re

from scripts.fabrica.agente import PERMISSOES

ROTULO_DE_REVISAO = "fabrica:revisar"
LIGADA = "ligada"
TETO_POR_DIA = 20


def numero_do_teto(texto):
    return int(texto) if re.fullmatch(r"[0-9]{1,3}", texto or "") else TETO_POR_DIA


def da_pr(evento, repositorio):
    pr = evento["pull_request"]
    origem = ((pr["head"].get("repo") or {}).get("full_name") or "").lower()
    if evento.get("action") != "labeled" or evento["label"]["name"] != ROTULO_DE_REVISAO:
        return "a etiqueta não é a de revisão"
    if pr["state"] != "open":
        return "a PR não está aberta"
    if origem != repositorio.lower():
        return "a PR vem de um fork"
    if pr["base"]["ref"] != evento["repository"]["default_branch"]:
        return "a PR não aponta para a branch principal"
    return None


def recusa(evento, repositorio, permissao, uso):
    if uso["estado"] != LIGADA:
        return "a Fábrica está desligada"
    if permissao not in PERMISSOES:
        return "quem pôs a etiqueta não tem escrita no repositório"
    motivo = da_pr(evento, repositorio)
    if motivo:
        return motivo
    teto = numero_do_teto(uso["teto"])
    return f"o teto de {teto} execuções por dia acabou" if uso["hoje"] > teto else None


def head_mudou(evento, head_agora):
    return evento["pull_request"]["head"]["sha"] != head_agora
