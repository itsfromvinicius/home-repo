import json
import re

from scripts.coletor import guarda
from scripts.posts_x import fila, marcas_do_robo

MARCAS = ("24h", "7d", "30d")
MEDICOES = "bruto/x-medicoes.jsonl"
NUMERO = re.compile(r"/status/([0-9]+)")


def _inteiro(arquivo):
    try:
        dados = json.loads(arquivo.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    if not isinstance(dados, dict):
        raise ValueError(f"{arquivo.name} ilegível")
    return dados


def _so(tipo, itens):
    return [item for item in itens if isinstance(item, tipo)]


def _lista(valor):
    return valor if isinstance(valor, list) else []


def _registro(pasta):
    registro = _inteiro(pasta / "fila.json").get("registro", [])
    if not isinstance(registro, list):
        raise ValueError("registro da fila ilegível")
    return _so(dict, registro)


def _vinculos(pasta):
    for linha in _registro(pasta):
        if linha.get("situacao") == "saiu" and fila.rede_de(linha) == fila.DO_X:
            yield str(linha.get("id")), linha.get("ideia_id")
    for ficha in _so(dict, _inteiro(pasta / marcas_do_robo.ESTADO).values()):
        if ficha.get("fase") == "saiu":
            for numero in NUMERO.findall(" ".join(_so(str, _lista(ficha.get("links"))))):
                yield numero, ficha.get("ideia_id")


def _origens(pasta):
    achados = {}
    for numero, ident in _vinculos(pasta):
        if ident and isinstance(ident, str):
            achados.setdefault(numero, set()).add(ident)
    return {numero: idents.pop() for numero, idents in achados.items() if len(idents) == 1}


def _medidas(pasta):
    ultimas = {}
    for medida in sorted(guarda.ler(pasta.parent / MEDICOES), key=lambda linha: linha["data"]):
        post, marca, metricas = medida.get("post"), medida.get("marca"), medida.get("metricas")
        if isinstance(post, str) and isinstance(marca, str) and isinstance(metricas, dict):
            ultimas[post, marca] = {nome: valor if type(valor) is int else None for nome, valor in metricas.items()}
    return ultimas


def montar(pasta, numeros, caixa):
    try:
        origens, medidas = _origens(pasta), _medidas(pasta)
    except (OSError, ValueError):
        return dict.fromkeys(numeros)
    return {
        numero: {
            "ideia": caixa.get(origens.get(numero), {}).get("texto"),
            "leituras": [{"marca": marca, "metricas": medidas.get((f"x:{numero}", marca))} for marca in MARCAS],
        }
        for numero in numeros
    }
