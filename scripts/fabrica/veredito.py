import base64
import json
import re
from typing import NamedTuple

LIMPO, ACHADOS = "CLEAN", "FINDINGS"
RISCOS = ("BAIXA", "MÉDIA", "ALTA")
MAXIMO_DE_ACHADOS, MAXIMO_DE_LETRAS = 20, 1500
SEGREDO = re.compile(r"sk-ant-|gh[pousr]_\w{20}|github_pat_|PRIVATE KEY|AKIA[0-9A-Z]{12}|AIza[\w-]{20}|xox[abp]-|eyJ[\w-]{15,}\.eyJ")
ESQUEMA = {
    "type": "object", "additionalProperties": False, "required": ["veredito", "risco", "achados"],
    "properties": {
        "veredito": {"enum": [LIMPO, ACHADOS]},
        "risco": {"enum": list(RISCOS)},
        "achados": {"type": "array", "maxItems": MAXIMO_DE_ACHADOS, "items": {
            "type": "object", "additionalProperties": False, "required": ["arquivo", "linha", "problema"],
            "properties": {"arquivo": {"type": "string"}, "linha": {"type": "integer"}, "problema": {"type": "string"}}}},
    },
}


class Invalida(Exception):
    pass


class Registro(NamedTuple):
    head: str
    autor: str
    revisor: str
    conferencia: bool


def exigir(condicao, motivo):
    if not condicao:
        raise Invalida(motivo)


def formas_da_chave(chave):
    bruto = chave.encode()
    em_base64 = [base64.b64encode(b"x" * n + bruto).decode()[4:-4] for n in range(3)]
    return [chave, chave[::-1], bruto.hex(), *em_base64]


def tem_segredo(texto, chaves):
    junto = re.sub(r"\s", "", texto)
    formas = [forma for chave in chaves if chave for forma in formas_da_chave(chave)]
    return bool(SEGREDO.search(texto) or SEGREDO.search(junto)) or any(forma in junto for forma in formas)


def conferir_achado(achado, caminhos):
    exigir(isinstance(achado, dict) and set(achado) == {"arquivo", "linha", "problema"}, "achado fora do formato")
    exigir(achado["arquivo"] in caminhos, "achado em arquivo que a PR não muda")
    exigir(type(achado["linha"]) is int and achado["linha"] >= 0, "achado sem linha")
    problema = achado["problema"]
    exigir(isinstance(problema, str) and 0 < len(problema.strip()) and len(problema) <= MAXIMO_DE_LETRAS, "achado sem texto ou longo demais")


def validar(dado, caminhos):
    exigir(isinstance(dado, dict) and set(dado) == {"veredito", "risco", "achados"}, "resposta fora do formato")
    exigir(dado["veredito"] in (LIMPO, ACHADOS), "veredito desconhecido")
    exigir(dado["risco"] in RISCOS, "risco desconhecido")
    achados = dado["achados"]
    exigir(isinstance(achados, list) and len(achados) <= MAXIMO_DE_ACHADOS, "lista de achados fora do formato")
    for achado in achados:
        conferir_achado(achado, caminhos)
    exigir(bool(achados) == (dado["veredito"] == ACHADOS), "o veredito não combina com os achados")
    return dado


def ler_resposta(texto, caminhos, chaves=()):
    exigir(not tem_segredo(texto, chaves), "a resposta tem cara de segredo")
    try:
        fora = json.loads(texto)
    except ValueError as erro:
        raise Invalida("a resposta não é JSON") from erro
    exigir(isinstance(fora, dict) and fora.get("is_error") is False and fora.get("subtype") == "success", "o agente não terminou")
    dado = validar(fora.get("structured_output"), caminhos)
    exigir(not tem_segredo(json.dumps(dado, ensure_ascii=False), chaves), "a resposta tem cara de segredo")
    return dado


def limpo(texto):
    seguro = " ".join(texto.split()).replace("&", "&amp;").replace("<", "&lt;").replace("`", "'")
    return re.sub(r"(@|#(?=\d)|://|\]\()", lambda achado: achado.group(0)[0] + "\u200b" + achado.group(0)[1:], seguro)


def texto_do_registro(dado, registro):
    linhas = [
        "Registro da conferência do conserto" if registro.conferencia else "Registro de revisão independente", "",
        f"Veredito: {dado['veredito']}", f"Head: {registro.head}", f"Autor: {registro.autor}",
        f"Revisor: {registro.revisor}", f"Risco: {dado['risco']}",
    ]
    achados = [f"> {n}. {limpo(a['arquivo'])}, linha {a['linha']}: {limpo(a['problema'])}\n>" for n, a in enumerate(dado["achados"], 1)]
    return "\n".join(linhas + ([""] + achados if achados else [])) + "\n"


def marca(dado, registro):
    corpo = {"head": registro.head, "veredito": dado["veredito"], "risco": dado["risco"], "achados": dado["achados"]}
    return f"<!-- fabrica:{base64.b64encode(json.dumps(corpo, ensure_ascii=False).encode()).decode()} -->"


def ler_marca(corpo):
    achado = re.search(r"<!-- fabrica:([A-Za-z0-9+/=]+) -->\s*\Z", corpo or "")
    return json.loads(base64.b64decode(achado.group(1))) if achado else None
