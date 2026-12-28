import json
import math

from scripts.fabrica.medicao import instante
from scripts.freios.instalar import Falha

RESULTADOS = ("sucesso", "falha", "cancelada")
VEREDITOS = ("atingida", "fora da meta", "em regressão", "inconclusiva")
MOTIVOS = ("meta", "qualidade", "bloqueio", "teto")


def texto_cheio(valor):
    return isinstance(valor, str) and bool(valor.strip())


def numero_valido(valor):
    return type(valor) in (int, float) and math.isfinite(valor)


def positivo(valor):
    return numero_valido(valor) and valor >= 0


def inteiro(valor):
    return type(valor) is int and valor >= 1


def data(valor):
    if not texto_cheio(valor):
        return False
    try:
        instante(valor)
    except ValueError:
        return False
    return True


def textos(valor):
    return isinstance(valor, list) and all(map(texto_cheio, valor))


def nulo_ou(regra):
    return lambda valor: valor is None or regra(valor)


def um_de(*opcoes):
    return lambda valor: isinstance(valor, str) and valor in opcoes


META = {
    "nome": texto_cheio,
    "medida": um_de("tempo", "valor"),
    "sentido": um_de("teto", "piso"),
    "limite": numero_valido,
    "tolerancia": positivo,
}
ENTRADA = {
    "meta": META,
    "janela": {"inicio": data, "fim": data},
    "amostra_minima": inteiro,
    "baseline": {"casos": lambda v: textos(v) and bool(v), "p50": numero_valido, "pior": numero_valido},
    "limites": {"tentativas": inteiro, "prazo": data, "orcamento": positivo},
    "estado": {"agora": data, "gasto": positivo, "pendente": nulo_ou(texto_cheio), "bloqueio": nulo_ou(texto_cheio)},
    "candidatas": [{"id": texto_cheio, "hipotese": texto_cheio, "mudanca": texto_cheio}],
    "historico": [
        {
            "dados": texto_cheio,
            "baseline": texto_cheio,
            "veredito": um_de(*VEREDITOS),
            "acao": nulo_ou(texto_cheio),
            "encerrado": nulo_ou(um_de(*MOTIVOS)),
        }
    ],
    "elegiveis": [{"pr": inteiro, "shas": textos}],
}
TENTATIVA = {
    "numero": inteiro,
    "criada": data,
    "fim": nulo_ou(data),
    "resultado": nulo_ou(um_de(*RESULTADOS)),
    "custo": nulo_ou(positivo),
}


def esquema_da_entrada(medida):
    tentativa = {**TENTATIVA, "valor": nulo_ou(numero_valido)} if medida == "valor" else TENTATIVA
    item = {
        "pr": inteiro,
        "sha": texto_cheio,
        "substituido_por": nulo_ou(texto_cheio),
        "erros_esperados": textos,
        "erros_detectados": textos,
        "tentativas": [tentativa],
    }
    return {**ENTRADA, "serie": [item]}


def problemas(valor, esquema, onde):
    if isinstance(esquema, dict):
        return problemas_do_objeto(valor, esquema, onde)
    if isinstance(esquema, list):
        if not isinstance(valor, list):
            return [f"{onde}: precisa ser lista"]
        return [p for n, um in enumerate(valor) for p in problemas(um, esquema[0], f"{onde}[{n}]")]
    return [] if esquema(valor) else [f"{onde}: valor inválido"]


def problemas_do_objeto(valor, esquema, onde):
    if not isinstance(valor, dict):
        return [f"{onde}: precisa ser objeto"]
    achados = [f"{onde}.{campo}: campo faltando" for campo in esquema if campo not in valor]
    achados += [f"{onde}.{campo}: campo desconhecido" for campo in valor if campo not in esquema]
    for campo, regra in esquema.items():
        if campo in valor:
            achados += problemas(valor[campo], regra, f"{onde}.{campo}")
    return achados


def conferir(entrada):
    meta = entrada.get("meta") if isinstance(entrada, dict) else None
    medida = meta.get("medida") if isinstance(meta, dict) else None
    achados = problemas(entrada, esquema_da_entrada(medida), "entrada")
    if achados:
        return achados
    if medida == "tempo" and entrada["meta"]["sentido"] != "teto":
        achados.append("entrada.meta.sentido: meta de tempo só aceita teto")
    if instante(entrada["janela"]["fim"]) <= instante(entrada["janela"]["inicio"]):
        achados.append("entrada.janela: o fim precisa vir depois do começo")
    ids = [uma["id"] for uma in entrada["candidatas"]]
    if len(ids) != len(set(ids)):
        achados.append("entrada.candidatas: id repetido")
    return achados


def sem_chave_repetida(pares):
    objeto = dict(pares)
    if len(objeto) != len(pares):
        raise ValueError("chave repetida no JSON")
    return objeto


def recusar_constante(nome):
    raise ValueError(f"número inválido no JSON: {nome}")


def ler_arquivo(caminho):
    try:
        with open(caminho, encoding="utf-8") as arquivo:
            return json.load(arquivo, object_pairs_hook=sem_chave_repetida, parse_constant=recusar_constante)
    except (OSError, ValueError) as erro:
        raise Falha(f"não li a entrada {caminho}: {erro}") from erro
