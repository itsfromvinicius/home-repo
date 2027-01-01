import json
from pathlib import Path

from scripts.fabrica.entrega import git
from scripts.fabrica.retorno import MARCA

NOME = "prova-do-revisor.json"
ARQUIVO = Path("/tmp") / NOME
TESTES_DE_TELA = (".test.cjs", ".test.mjs", ".test.ts")


def foi_a_segunda(registros):
    return sum(bool(MARCA.search(texto)) for texto in registros) >= 2


def commits_do_revisor(inicial, ponta):
    return git("rev-list", "--reverse", f"{inicial}..{ponta}").split()


def mexidos(commit):
    nomes = git("diff", "--name-only", "--no-renames", "-z", f"{commit}^", commit)
    return [nome for nome in nomes.split("\0") if nome]


def de_teste(nome):
    return nome.startswith("scripts/") and Path(nome).name.startswith("test_") and nome.endswith(".py")


def muda_codigo(commit):
    return any(not (nome.lower().endswith((".md", *TESTES_DE_TELA)) or de_teste(nome)) for nome in mexidos(commit))


def provados(pasta, ponta):
    try:
        dados = json.loads((pasta / NOME).read_text(encoding="utf-8"))
        return set(dados["provados"]) if dados["ponta"] == ponta else set()
    except (OSError, ValueError, KeyError, TypeError):
        return set()


def sem_prova(pasta, inicial, ponta):
    vistos = provados(pasta, ponta)
    return [c for c in commits_do_revisor(inicial, ponta) if c not in vistos and muda_codigo(c)]
