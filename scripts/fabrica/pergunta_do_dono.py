import json
import re

from scripts.freios.registro_texto import linhas_do_corpo, trecho_da_secao, valores_de

CARTAO = ("Muda", "Blast Radius", "Desfazer", "Recomendo")
MAIOR_TITULO = 12
NOME_OU_NUMERO = re.compile(r"[\d#/\\`_<>]|\w\.[a-z]\w{0,4}\b|\bneeds-a\b|\bagent:", re.I)
TERMO_TECNICO = re.compile(
    r"\b(PRs?|pull request|workflows?|fluxos?|commits?|merge|mescla\w*|branch|ramos?|push|deploy|hooks?"
    r"|checks?|CI|tokens?|lint|scripts?|issues?|SHA|runner|jobs?|labels?|etiquetas?|prompts?|YAML|JSON"
    r"|API|artefatos?|mutantes?|Actions)\b",
    re.I,
)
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


def titulo_claro(texto):
    frase = re.split(r"(?<=[.!?;])\s", (texto or "").strip())[0].rstrip(".;! ")
    if not 0 < len(frase.split()) <= MAIOR_TITULO or NOME_OU_NUMERO.search(frase) or TERMO_TECNICO.search(frase):
        return None
    return frase[0].upper() + frase[1:]


def cartao_para_decidir(corpo):
    linhas = [um.texto for um in trecho_da_secao(linhas_do_corpo(corpo), "Para decidir") or []]
    return {nome: (valores_de(linhas, nome) or [""])[0].strip("* ") for nome in CARTAO}


def escrever_cartao(corpo):
    cartao = cartao_para_decidir(corpo)
    linhas = [f"- **{nome}:** {valor}" for nome, valor in cartao.items() if valor]
    return "\n".join(["## Para decidir", "", *linhas]) + "\n\n" if linhas else ""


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
