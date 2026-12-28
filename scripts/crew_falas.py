import glob
import json
import os

Fail = None
crew = None

SUFIXO = ".inbox.falas"
REPETIDA = (
    " || REPETIDA: a entrega anterior desta fala ficou incerta. Se ela já está na conversa, não a execute de novo."
)
PERGUNTA = (
    "Uma fala sua não entrou na conversa de %s depois de %d tentativas e está guardada na caixa: «%s». "
    "Confira o disco e a permissão do arquivo da conversa."
)
RECOMENDO = "Resolver a causa e escrever a fala de novo: ela não é mais repetida sozinha."


def arquivo(chefe):
    return os.path.join(crew.STATE, "_chief", chefe + SUFIXO)


def guardadas(chefe):
    return crew.jsonl_entries(arquivo(chefe), crew.jsonl_lines(arquivo(chefe)))[0]


def linha(texto):
    try:
        fala = json.loads(texto)
        return fala["line"] + (REPETIDA if fala["incerta"] or fala["parada"] else "")
    except (ValueError, KeyError, TypeError):
        return texto


def a_entregar(chefe):
    return any(not fala["parada"] for fala in guardadas(chefe))


def avisar_o_dono(chefe, fala):
    pergunta = PERGUNTA % (chefe, fala["vezes"], fala["line"].split(" || ")[0])
    pedido = dict(question=pergunta, recommend=RECOMENDO, origem=fala["id"])
    crew.module("crew_conversa").register("chief", "home-repo", pedido, "dono")


def rodada():
    avisadas = {decisao.get("origem") for decisao in crew.decisions().values()}
    erros = []
    for caminho in sorted(glob.glob(os.path.join(glob.escape(crew.STATE), "_chief", "*" + SUFIXO))):
        chefe = os.path.basename(caminho)[: -len(SUFIXO)]
        for fala in guardadas(chefe):
            if not fala["parada"] or fala["id"] in avisadas:
                continue
            try:
                avisar_o_dono(chefe, fala)
            except (Fail, OSError) as e:
                erros.append("%s: %s" % (chefe, getattr(e, "error", e)))
    return "; ".join(erros)
