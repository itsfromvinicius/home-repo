import json
import re

BLOCO = re.compile(r"<!-- fabrica:decisao\n(.{1,4000}?)\n-->", re.S)
CAMPOS = ("pergunta", "recomendada", "motivo", "se_errar")
MAIOR_CAMPO = 300


def curto(valor):
    return isinstance(valor, str) and 0 < len(valor.strip()) and len(valor) <= MAIOR_CAMPO and "\n" not in valor


def valida(dados):
    if not isinstance(dados, dict) or set(dados) != {*CAMPOS, "opcoes"}:
        return False
    opcoes = dados["opcoes"]
    if not isinstance(opcoes, list) or len(opcoes) not in (2, 3) or not all(map(curto, opcoes)):
        return False
    return len(set(opcoes)) == len(opcoes) and all(curto(dados[c]) for c in CAMPOS) and dados["recomendada"] in opcoes


def escrever(dados):
    texto = json.dumps(dados, ensure_ascii=False).replace(">", "\\u003e")
    return f"<!-- fabrica:decisao\n{texto}\n-->"


def ler(texto):
    achado = BLOCO.search((texto or "").replace("\r\n", "\n"))
    if not achado:
        return None
    try:
        dados = json.loads(achado[1])
    except ValueError:
        return None
    return dados if valida(dados) else None
