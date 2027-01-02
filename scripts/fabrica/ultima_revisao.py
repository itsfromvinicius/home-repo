import json
from pathlib import Path

from scripts.fabrica.entrega import git
from scripts.fabrica.retorno import MARCA
from scripts.freios.registro_da_pr import PERIGO_QUE_SEMPRE_CONSERTA

NOME = "prova-do-revisor.json"
ARQUIVO = Path("/tmp") / NOME
TESTES_DE_TELA = (".test.cjs", ".test.mjs", ".test.ts")
PEDE_SEGUNDA = "- Pede segunda revisão: "
SEM_TESTE = "- Sem teste na segunda revisão: "


def foi_a_segunda(registros):
    return sum(bool(MARCA.search(texto)) for texto in registros) >= 2


def commits_do_revisor(inicial, ponta):
    return git("rev-list", "--reverse", f"{inicial}..{ponta}").split()


def mexidos(commit):
    nomes = git("diff", "--name-only", "--no-renames", "-z", f"{commit}^", commit)
    return [nome for nome in nomes.split("\0") if nome]


def de_teste(nome):
    return nome.startswith("scripts/") and Path(nome).name.startswith("test_") and nome.endswith(".py")


def de_tela(nome):
    return nome.endswith(TESTES_DE_TELA)


def muda_codigo(commit):
    return any(not (nome.lower().endswith((".md", *TESTES_DE_TELA)) or de_teste(nome)) for nome in mexidos(commit))


def lido(pasta, ponta, campo):
    try:
        dados = json.loads((pasta / NOME).read_text(encoding="utf-8"))
        return dados[campo] if dados["ponta"] == ponta else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def provados(pasta, ponta):
    return set(lido(pasta, ponta, "provados") or ())


def provas_medidas(pasta, ponta):
    return lido(pasta, ponta, "provas") or {}


def sem_prova(pasta, inicial, ponta):
    vistos = provados(pasta, ponta)
    return [c for c in commits_do_revisor(inicial, ponta) if c not in vistos and muda_codigo(c)]


def caso_serio(ditos, commits, faltam):
    if any(um["danger"] == PERIGO_QUE_SEMPRE_CONSERTA for um in ditos):
        return "o revisor consertou achado de Perigo 5"
    if faltam:
        return "o revisor mudou código sem teste que falhe sem o conserto e passe com ele"
    if not all(any(commit.startswith(um["commit"]) for um in ditos) for commit in commits):
        return "o revisor não disse o Perigo de um commit dele"
    return None


def dito_no_registro(registro, marca):
    ditos = [linha for linha in registro.splitlines() if linha.startswith(marca)]
    return ditos[0].removeprefix(marca) if ditos else None


def segunda_pedida(registro):
    return dito_no_registro(registro, PEDE_SEGUNDA)


def sem_teste_na_segunda(registro):
    return (dito_no_registro(registro, SEM_TESTE) or "").split()
