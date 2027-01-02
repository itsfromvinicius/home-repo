import re
import subprocess
from typing import NamedTuple

from scripts.freios.github_api import ErroDoGitHub
from scripts.freios.registro_texto import linhas_que_valem

CAMPO = "Depende da PR"
NUMEROS = re.compile(r"#[1-9][0-9]{0,6}(?:(?: *, *| +e +)#[1-9][0-9]{0,6})*")
LINHA = re.compile(
    rf"(?:\[[ x]\] *)?depende das? prs?(?:\s*:(?P<campo>.*)|\s+(?P<solta>{NUMEROS.pattern})\b.*)", re.IGNORECASE
)
CORRIGIR = f"Corrija a linha `{CAMPO}: #123` no corpo da issue, ou apague-a se não há dependência."


class Impedimento(NamedTuple):
    motivo: str
    saida: str = ""


def da_pr(numero, ler_pr):
    try:
        pr = ler_pr(numero)
        entrou, aberta = pr["merged"], pr["state"] == "open"
        na_principal = pr["base"]["ref"] == pr["base"]["repo"]["default_branch"]
    except (ErroDoGitHub, subprocess.CalledProcessError, KeyError, TypeError) as erro:
        if getattr(erro.__cause__, "code", None) == 404:
            return Impedimento(f"#{numero} não é uma PR deste repositório", CORRIGIR)
        return Impedimento(f"não consegui conferir a PR #{numero}")
    if entrou:
        return None if na_principal else Impedimento(f"a PR #{numero} entrou fora da main", CORRIGIR)
    if aberta:
        return Impedimento(f"espera a PR #{numero} entrar na main")
    return Impedimento(f"a PR #{numero} fechou sem entrar", CORRIGIR)


def registradas(corpo):
    linhas = filter(None, (LINHA.fullmatch(linha.texto) for linha in linhas_que_valem(corpo)))
    return [(linha["campo"] or linha["solta"] or "").strip() for linha in linhas]


def impedimento(corpo, ler_pr):
    valores = registradas(corpo)
    if not all(NUMEROS.fullmatch(valor) for valor in valores):
        return Impedimento(f"a linha `{CAMPO}` está ilegível", CORRIGIR)
    numeros = dict.fromkeys(int(numero) for valor in valores for numero in re.findall(r"[0-9]+", valor))
    return next(filter(None, (da_pr(numero, ler_pr) for numero in numeros)), None)
