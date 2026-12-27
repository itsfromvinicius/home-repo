import re

Fail = None
crew = None

FLAG = "--esforco-alto-do-dono"
PERMITIDOS = ("off", "minimal", "low", "medium")
NO_NOME = re.compile(r"\bx?high\b", re.IGNORECASE)
AJUDA = "só o dono libera high ou acima, e só para esta tarefa: as palavras dele, entre aspas; o chief nunca usa por conta própria"
AO_RETOMAR = AJUDA + ". Só mantém o esforço em que a conversa estava: não sobe quem já está em medium"


def palavras_do_dono(a):
    palavras = getattr(a, "esforco_alto_do_dono", None)
    if palavras is not None and len(palavras.split()) < 2:
        raise Fail("route", "%s precisa das palavras do dono que pediram o esforço alto nesta tarefa, entre aspas" % FLAG)
    return palavras


def alto(modelo, nivel):
    if crew.module("crew_agy").eh_agy(modelo):
        return bool(NO_NOME.search(modelo))
    return nivel not in PERMITIDOS


def recusar(modelo, nivel, palavras):
    if alto(modelo, nivel) and not palavras:
        raise Fail("route", "%s:%s passa de medium, e o dono só deixa abrir worker em low ou medium. Se ele pediu mais para esta tarefa, acrescente %s \"<palavras do dono>\"" % (modelo, nivel, FLAG))


def anotar(meta, a):
    palavras = palavras_do_dono(a)
    if palavras:
        meta["esforco_do_dono"] = palavras


def baixar(meta, modelo, nivel):
    if not nivel or meta.get("esforco_do_dono") or not alto(modelo, nivel):
        return nivel
    return "medium"


def argumento(s, ajuda=AJUDA):
    s.add_argument(FLAG, metavar="PALAVRAS", help=ajuda)


def repassar(a):
    palavras = getattr(a, "esforco_alto_do_dono", None)
    return [] if palavras is None else ["%s=%s" % (FLAG, palavras)]
