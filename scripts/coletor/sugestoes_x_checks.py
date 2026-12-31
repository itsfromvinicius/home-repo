import json
import re
from collections import Counter

from scripts.coletor import segredo
from scripts.video.escrita import conferencia

TIPOS = ("reply", "quote", "ideia")
TESTES = ("texto", "voz", "contribuicao")
DE_CODIGO = "js|jsx|ts|tsx|mjs|cjs|py|json|yaml|yml|toml|css|html|sql|txt|csv|md"
DOMINIO = rf"\b[\w-]+\.(?!(?:{DE_CODIGO})\b(?!/))[a-z]{{2,24}}\b"
EMOJI = r"[\u231a\u231b\u23e9-\u23fa\u2600-\u27bf\u2b00-\u2bff\ufe0f\U0001f000-\U0001faff]"
PROIBIDO = re.compile(rf"@|#\w|https?:|www\.|{DOMINIO}|{EMOJI}", re.I)
NAO_BARRAM = ("primeira-linha", "ponto-final")


def _ler(resposta, campo):
    dados = json.loads(resposta[resposta.index("{") : resposta.rindex("}") + 1])
    itens = dados[campo]
    if not isinstance(itens, list):
        raise ValueError(f"{campo}: esperava uma lista")
    return (i for i in itens if isinstance(i, dict))


def _texto(valor):
    if not isinstance(valor, str) or not 3 <= len(valor.strip()) <= 240:
        return ""
    if PROIBIDO.search(valor) or segredo.sem_segredo(valor) != valor:
        return ""
    return valor.strip() if not conferencia.do_texto(valor, "post", fora=NAO_BARRAM).avisos else ""


def _motivo(valor):
    if not isinstance(valor, str) or PROIBIDO.search(valor) or segredo.sem_segredo(valor) != valor:
        return ""
    limpo = " ".join(valor.split())
    return limpo if 0 < len(limpo) <= 120 else ""


def candidatos(resposta, n_posts, fontes):
    encontrados = []
    for i in _ler(resposta, "sugestoes"):
        n, tipo, fonte = (i.get(k) for k in ("n", "tipo", "fonte"))
        if type(n) is not int or not 0 <= n < n_posts or tipo not in TIPOS:
            continue
        if not isinstance(fonte, str) or fonte not in fontes:
            continue
        corpo, motivo = _texto(i.get("texto")), _motivo(i.get("motivo"))
        if corpo and motivo:
            encontrados.append({"n": n, "tipo": tipo, "fonte": fonte, "texto": corpo, "motivo": motivo})
    totais = Counter((i["n"], i["tipo"]) for i in encontrados)
    return [i for i in encontrados if totais[i["n"], i["tipo"]] == 1]


def passaram(resposta, propostas):
    fichas = [i for i in _ler(resposta, "pareceres") if type(i.get("chave")) is int]
    totais = Counter(i["chave"] for i in fichas)
    aceitas = {i["chave"] for i in fichas if totais[i["chave"]] == 1 and all(i.get(k) is True for k in TESTES)}
    return [i for n, i in enumerate(propostas) if n in aceitas]
