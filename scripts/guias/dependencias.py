import ast
import warnings
from collections import defaultdict
from fnmatch import fnmatchcase
from importlib.util import resolve_name

from scripts.guias.arvore import Falha, blobs


def _ler(fonte):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        return ast.parse(fonte.decode("utf-8-sig"))


def _modulos(modulo, pacote):
    for no in ast.walk(modulo):
        if isinstance(no, ast.Import):
            for nome in no.names:
                yield nome.name
        elif isinstance(no, ast.ImportFrom):
            origem = resolve_name("." * no.level + (no.module or ""), pacote)
            yield origem
            for nome in no.names:
                yield f"{origem}.{nome.name}"


def _importados(modulo, pacote):
    for nome in _modulos(modulo, pacote):
        partes = nome.split(".")
        yield "/".join(partes) + ".py"
        for i in range(1, len(partes) + 1):
            yield "/".join(partes[:i]) + "/__init__.py"


def _pedacos(no):
    if isinstance(no, ast.BinOp) and isinstance(no.op, ast.Div):
        return [*_pedacos(no.left), no.right]
    if isinstance(no, ast.Call) and getattr(no.func, "attr", None) == "join":
        return no.args
    return [no]


def _escritos(no):
    pedacos = _pedacos(no)
    textos = [p.value if isinstance(p, ast.Constant) and isinstance(p.value, str) else None for p in pedacos]
    inicio = max((i + 1 for i, texto in enumerate(textos) if texto is None), default=0)
    caminho = "/".join(textos[inicio:]).strip("/")
    pasta, barra, _ = caminho.partition("/")
    if barra and "*" not in pasta:
        yield caminho
    dentro = ast.iter_child_nodes(no) if pedacos == [no] else pedacos
    for filho in dentro:
        yield from _escritos(filho)


def _aponta(escrito, arquivo):
    return arquivo.startswith(escrito + "/") or arquivo.endswith("/" + escrito) or fnmatchcase(arquivo, escrito)


def _usados(fonte, pacote, externos):
    try:
        modulo = _ler(fonte)
        achados = externos.intersection(_importados(modulo, pacote))
    except (SyntaxError, ValueError, ImportError) as erro:
        raise Falha("não entendi as importações do vídeo") from erro
    escritos = set(_escritos(modulo))
    return achados | {arquivo for arquivo in externos if any(_aponta(escrito, arquivo) for escrito in escritos)}


def usadas(raiz, fontes, externos):
    pacotes = defaultdict(set)
    for caminho, sha in fontes:
        pacotes[sha].add(caminho.rpartition("/")[0].replace("/", "."))
    achadas = set()
    for sha, fonte in blobs(raiz, pacotes):
        for pacote in pacotes[sha]:
            achadas |= _usados(fonte, pacote, externos)
    return achadas
