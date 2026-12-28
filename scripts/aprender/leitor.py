import json
import re
from datetime import UTC, datetime

ARQUIVO, ANOTACOES = "posts/leitor.json", "posts/leitor.jsonl"
MODOS = DESLIGADO, ANOTA, BARRA = ("desligado", "anota", "barra")
NUMERO = re.compile(r"\d+(?:[.,]\d+)*")
INSTRUCAO = """Você nunca viu o projeto de quem escreveu o TEXTO. Leia só o que está nele.
Faça um item para cada número e para cada nome ou sigla do TEXTO: o trecho copiado letra por letra, o significado que você tira dele, e sei = false se você não conhece a coisa ou não entende a contagem. Não chute.
Responda só com este JSON, sem nada em volta: {"itens": [{"trecho": "...", "quer_dizer": "...", "sei": true}], "resumo": "o que o TEXTO diz"}"""


class LeituraTorta(ValueError):
    pass


def modo(pasta):
    arquivo = pasta / ARQUIVO
    if not arquivo.is_file():
        return DESLIGADO
    escolhido = json.loads(arquivo.read_text(encoding="utf-8")).get("modo")
    if escolhido not in MODOS:
        raise LeituraTorta(f"{ARQUIVO}: modo precisa ser {', '.join(MODOS)}")
    return escolhido


def montar(texto):
    return f"{INSTRUCAO}\n\n<TEXTO>\n{texto.strip()}\n</TEXTO>\n"


def conferir(resposta, texto):
    try:
        dados = json.loads(resposta[resposta.index("{") : resposta.rindex("}") + 1])
        itens, resumo = dados["itens"], dados["resumo"]
        if not isinstance(itens, list) or not resumo.strip():
            raise LeituraTorta("o leitor precisa dar uma lista de itens e um resumo")
        lidos = [(item["trecho"], item["quer_dizer"].strip(), item["sei"]) for item in itens]
        if not all(
            trecho and trecho in texto and quer_dizer and isinstance(sei, bool) for trecho, quer_dizer, sei in lidos
        ):
            raise LeituraTorta("o leitor citou trecho ausente do TEXTO, ou deixou campo vazio")
    except (KeyError, TypeError, AttributeError, ValueError) as erro:
        raise LeituraTorta(f"o leitor não respondeu no formato pedido ({erro})") from erro
    cobertos = {numero for trecho, _, _ in lidos for numero in NUMERO.findall(trecho)}
    faltam = sorted(set(NUMERO.findall(texto)) - cobertos)
    if faltam:
        raise LeituraTorta(f"o leitor pulou o número {', '.join(faltam)}")
    return [{"trecho": trecho, "quer_dizer": quer_dizer, "sei": sei} for trecho, quer_dizer, sei in lidos]


def ler(perguntar, texto):
    try:
        return conferir(perguntar(montar(texto)), texto)
    except LeituraTorta:
        return conferir(perguntar(montar(texto)), texto)


def motivos(itens):
    return [
        {
            "trecho": item["trecho"],
            "porque": f"quem lê só o post fica sem entender. Leitura dele: {item['quer_dizer']}",
            "troca": "",
        }
        for item in itens
        if not item["sei"]
    ]


def anotar(pasta, post, texto, achado):
    linha = {"quando": datetime.now(UTC).isoformat(timespec="seconds"), "post": post, "texto": texto, **achado}
    with open(pasta / ANOTACOES, "a", encoding="utf-8") as arquivo:
        arquivo.write(json.dumps(linha, ensure_ascii=False) + "\n")
