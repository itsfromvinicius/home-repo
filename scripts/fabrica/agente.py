import argparse
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

PERMISSOES = {"admin", "maintain", "write"}
PROTEGIDOS = (
    ".github/",
    "scripts/freios/",
    "scripts/fabrica/",
    "scripts/crew",
    ".githooks/",
    ".agents/skills/",
    ".git/",
    ".pi/",
    ".claude/",
    ".gitmodules",
    ".gitattributes",
    "model_routing.json",
    "repos.json",
)
NOMES = ("agents.md", "claude.md")
MODOS_DE_LIGACAO = ("120000", "160000")
CABECALHO = re.compile(r":(\d{6}) (\d{6}) [0-9a-f]+ [0-9a-f]+ [A-Z]\d*")


class ListaCortada(ValueError):
    pass


class Mudanca(NamedTuple):
    caminho: str
    ligacao: bool


def ler_mudancas(bruto):
    *campos, sobra = bruto.split("\0")
    cabecalhos, caminhos = [CABECALHO.fullmatch(campo) for campo in campos[::2]], campos[1::2]
    if sobra or not campos or len(cabecalhos) != len(caminhos) or not all(cabecalhos) or not all(caminhos):
        raise ListaCortada("a lista de mudanças veio vazia ou cortada")
    return [
        Mudanca(caminho, not set(cabecalho.groups()).isdisjoint(MODOS_DE_LIGACAO))
        for cabecalho, caminho in zip(cabecalhos, caminhos, strict=True)
    ]


def decidir(evento, rotulo, rotulo_agente, permissao):
    return "implementar" if (evento, rotulo) == ("issues", rotulo_agente) and permissao in PERMISSOES else ""


def caminhos_do_repo():
    raiz = str(Path(__file__).resolve().parents[2])
    if raiz not in sys.path:
        sys.path.append(raiz)
    from scripts.freios import caminhos_do_repo as modulo

    return modulo


def protegidos_em(mudancas, do_repo=()):
    protegidos = tuple(p.lower() for p in PROTEGIDOS)
    casa = caminhos_do_repo().casa
    return [
        caminho
        for caminho, ligacao in mudancas
        if ligacao
        or ".." in caminho.split("/")
        or caminho.lower().startswith(protegidos)
        or caminho.lower().rsplit("/", 1)[-1] in NOMES
        or casa(caminho, do_repo)
    ]


def proibidos(bruto, do_repo=()):
    return protegidos_em(ler_mudancas(bruto), do_repo)


def permissao_de(repo, usuario):
    feito = subprocess.run(
        ["gh", "api", f"repos/{repo}/collaborators/{usuario}/permission", "--jq", ".permission"],
        capture_output=True,
        text=True,
        check=False,
    )
    return feito.stdout.strip() if feito.returncode == 0 else ""


def liberar(ambiente):
    permissao = permissao_de(ambiente["REPO"], ambiente["SENDER"])
    tipo = decidir(ambiente["EVENTO"], ambiente["ROTULO"], ambiente["ROTULO_AGENTE"], permissao)
    with open(ambiente["GITHUB_OUTPUT"], "a", encoding="utf-8") as saida:
        saida.write(f"tipo={tipo}\n")
    return 0


def conferir(caminho):
    bruto = Path(caminho).read_bytes().decode("utf-8", errors="replace")
    if not bruto:
        print("✗ o agente não mudou nada")
        return 1
    try:
        mudancas = ler_mudancas(bruto)
    except ListaCortada as corte:
        print(f"✗ não li a mudança do agente: {corte}")
        return 1
    lista = caminhos_do_repo()
    try:
        do_repo = lista.da_base_local(".")
    except lista.ListaNaoLida as erro:
        print(f"✗ {erro}")
        return 1
    ruins = protegidos_em(mudancas, do_repo)
    if ruins:
        print("✗ a mudança do agente toca o que ele não pode alterar: " + ", ".join(ruins) + lista.aviso(do_repo))
    return 1 if ruins else 0


def main(argv=None):
    analisador = argparse.ArgumentParser(prog="python -m scripts.fabrica.agente")
    comandos = analisador.add_subparsers(dest="comando", required=True)
    comandos.add_parser("liberar")
    comandos.add_parser("conferir").add_argument("bruto")
    args = analisador.parse_args(argv)
    if args.comando == "liberar":
        return liberar(os.environ)
    return conferir(args.bruto)


if __name__ == "__main__":
    sys.exit(main())
