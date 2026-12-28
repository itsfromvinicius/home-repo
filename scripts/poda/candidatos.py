import posixpath
import re
import unicodedata
from dataclasses import dataclass

from scripts.poda.referencia import candidatos_de_caminho

SCRIPT_CHAMADO = re.compile(
    r"(?<![\w./-])(?:python3?|bash|sh|node)[ \t]+(?:-[BIuX][ \t]+)*"
    r"(?P<alvo>-m[ \t]+[A-Za-z_][\w.]*\w|[\w.-]+(?:/[\w.-]+)+\.(?:py|sh|mjs|cjs|js|ts))(?![\w/<*{$-])"
)
PALAVRA = re.compile(r"[a-z0-9_]{4,}")
VAZIAS = frozenset("como para pela pelo quando onde esta este essa esse isso sobre entre cada mais".split())


@dataclass(frozen=True)
class SemAlvo:
    arquivo: str
    linha: int
    comando: str
    novo: bool


def _alvos(origem, alvo):
    if not alvo.startswith("-m"):
        return candidatos_de_caminho(origem, alvo)
    modulo = alvo.split()[1].replace(".", "/")
    return [f"{modulo}.py", f"{modulo}/__main__.py"]


def _e_deste_repo(arvore, alvo, candidatos):
    pastas = arvore.agora | arvore.antes
    if alvo.startswith("-m"):
        return alvo.split()[1].split(".")[0] in pastas
    return any(posixpath.dirname(c) in pastas for c in candidatos)


def _chamadas(texto):
    for numero, linha in enumerate(texto.splitlines(), 1):
        for m in SCRIPT_CHAMADO.finditer(linha):
            yield numero, m[0], m["alvo"]


def _falta_o_alvo(arvore, alvo, candidatos):
    if not _e_deste_repo(arvore, alvo, candidatos):
        return False
    return not any(map(arvore.existe, candidatos)) and not any(map(arvore.ignorado, candidatos))


def comandos_sem_alvo(arvore, lidos):
    achados = []
    for arquivo, texto in lidos.items():
        antes = arvore.texto_antes(arquivo)
        for numero, comando, alvo in _chamadas(texto):
            candidatos = _alvos(arquivo, alvo)
            if _falta_o_alvo(arvore, alvo, candidatos):
                ja_era = comando in antes and not any(c in arvore.antes for c in candidatos)
                achados.append(SemAlvo(arquivo, numero, comando, not ja_era))
    return tuple(achados)


def palavras(texto):
    sem_acento = unicodedata.normalize("NFKD", texto.casefold()).encode("ascii", "ignore").decode()
    return {palavra.removesuffix("s") for palavra in PALAVRA.findall(sem_acento) if palavra not in VAZIAS}


def sem_palavra_da_tarefa(lidos, tarefa):
    procuradas = palavras(tarefa)
    return tuple(a for a, texto in lidos.items() if not procuradas & palavras(texto))
