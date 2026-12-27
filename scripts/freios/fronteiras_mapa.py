import json
import posixpath
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from scripts.freios.contexto import carregar_json

LISTA = "scripts/freios/fronteiras.json"
A_CAMINHO = "fronteiras_a_caminho.json"
RAIZ_PYTHON = "scripts"
JS = (".js", ".mjs", ".cjs", ".ts", ".mts", ".tsx", ".jsx")


@dataclass
class Modulo:
    pasta: str
    arquivos: list = field(default_factory=list)
    entradas: set = field(default_factory=set)


def ler_listas(ctx):
    dona = carregar_json("fronteiras.json")
    chegando = carregar_json(A_CAMINHO)
    dona = {**dona, "toleradas": {tipo: linhas + chegando[tipo] for tipo, linhas in dona["conhecidas"].items()}}
    proposta = json.loads(ctx.ler(ctx.arquivos[LISTA]).decode("utf-8"))
    return dona, proposta


def nome_python(caminho):
    return caminho.removesuffix(".py").removesuffix("/__init__").replace("/", ".")


def pastas_sem_init(caminhos):
    pastas = {pasta.as_posix() for caminho in caminhos for pasta in PurePosixPath(caminho).parents}
    return sorted(p for p in pastas if p != "." and f"{p}/__init__.py" not in caminhos)


def eh_teste(caminho):
    return any(parte.startswith("test_") for parte in caminho.split("/"))


def pasta_python(caminho, prefixos):
    pasta, arquivo = posixpath.split(caminho)
    if pasta != RAIZ_PYTHON:
        return pasta
    nome = arquivo.removeprefix("test_").removesuffix(".py")
    return next((dono for dono, prefixo in prefixos.items() if nome.split("_")[0] == prefixo), None)


def modulos_python(caminhos, lista):
    modulos = {}
    for caminho in sorted(caminhos):
        pasta = pasta_python(caminho, lista["prefixos"])
        if pasta:
            modulos.setdefault(pasta, Modulo(pasta)).arquivos.append(caminho)
    for pasta, modulo in modulos.items():
        modulo.entradas = {
            f"{posixpath.join(_onde(pasta, lista), nome)}.py" for nome in lista["entradas"].get(pasta, [])
        }
        modulo.entradas.add(f"{pasta}/__init__.py")
    return modulos


def _onde(pasta, lista):
    return RAIZ_PYTHON if pasta in lista["prefixos"] else pasta


def escondidos(modulo):
    return [c for c in modulo.arquivos if c not in modulo.entradas and not eh_teste(c)]


def entradas_js(modulo, entradas, prefixos):
    onde = posixpath.dirname(modulo) if modulo in prefixos else modulo
    return [f"{onde}/{nome}" for nome in entradas.get(modulo, [])]


def pastas_js(caminhos):
    return sorted({posixpath.dirname(c) for c in caminhos} - {"", RAIZ_PYTHON})
