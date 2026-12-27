from functools import lru_cache

Fail = None
crew = None


def veredito(pr, registro):
    head = pr["headRefOid"]
    if registro.get("authorAssociation") not in crew.module("crew_porta").freios()[0].QUEM_REGISTRA:
        return None
    if registro.get("state") in ("PENDING", "DISMISSED"):
        return None
    if "state" in registro and (registro.get("commit") or {}).get("oid") != head:
        return None
    corpo = registro.get("body") or ""
    if "veredito" not in corpo.lower():
        return None
    return conferir(corpo, head, (pr.get("author") or {}).get("login"))


@lru_cache(maxsize=128)
def conferir(corpo, head, autor):
    _, regras, texto = crew.module("crew_porta").freios()
    linhas = regras.textos_do_registro(corpo)
    if regras.falta_do_registro(linhas, autor) or texto.falta_do_head(linhas, head, ""):
        return None
    ditos = texto.valores_de(linhas, "Veredito")
    achados = texto.valores_de(linhas, "Achados")
    if len(ditos) != 1 or len(achados) != 1 or not achados[0].isdecimal() or regras.falta_nos_registros([corpo], head):
        return None
    return ditos[0]


def revisao(pr):
    registros = (pr.get("reviews") or []) + (pr.get("comments") or [])
    validos = {veredito(pr, r) for r in registros}
    if "FINDINGS" in validos:
        return "revisão registrada com achados"
    if "CLEAN" in validos:
        return "revisão registrada CLEAN"
