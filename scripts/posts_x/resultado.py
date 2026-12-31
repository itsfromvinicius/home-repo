import re

from scripts.coletor import guarda
from scripts.posts_x import fila, marcas_do_robo

MARCAS = ("24h", "7d", "30d")
MEDICOES = "bruto/x-medicoes.jsonl"
NUMERO = re.compile(r"/status/([0-9]+)")


def _vinculos(pasta):
    for linha in fila.ler(pasta)["registro"]:
        if linha.get("situacao") == "saiu" and fila.rede_de(linha) == fila.DO_X:
            yield str(linha.get("id")), linha.get("ideia_id")
    for ficha in marcas_do_robo.ler(pasta).values():
        if ficha.get("fase") == "saiu":
            for numero in NUMERO.findall(" ".join(ficha.get("links", []))):
                yield numero, ficha.get("ideia_id")


def _origens(pasta):
    achados = {}
    for numero, ident in _vinculos(pasta):
        if ident:
            achados.setdefault(numero, set()).add(ident)
    return {numero: idents.pop() for numero, idents in achados.items() if len(idents) == 1}


def _medidas(pasta):
    ultimas = {}
    for medida in sorted(guarda.ler(pasta.parent / MEDICOES), key=lambda linha: linha["data"]):
        ultimas[medida.get("post"), medida.get("marca")] = medida.get("metricas")
    return ultimas


def montar(pasta, numeros, caixa):
    origens, medidas = _origens(pasta), _medidas(pasta)
    return {
        numero: {
            "ideia": caixa.get(origens.get(numero), {}).get("texto"),
            "leituras": [{"marca": marca, "metricas": medidas.get((f"x:{numero}", marca))} for marca in MARCAS],
        }
        for numero in numeros
    }
