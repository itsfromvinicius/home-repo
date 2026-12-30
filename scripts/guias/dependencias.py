import ast
import warnings
from collections import defaultdict
from importlib.util import resolve_name

from scripts.guias.arvore import Falha, blobs


def _modulos(fonte, pacote):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        modulo = ast.parse(fonte.decode("utf-8-sig"))
    for no in ast.walk(modulo):
        if isinstance(no, ast.Import):
            for nome in no.names:
                yield nome.name
        elif isinstance(no, ast.ImportFrom):
            origem = resolve_name("." * no.level + (no.module or ""), pacote)
            yield origem
            for nome in no.names:
                yield f"{origem}.{nome.name}"


def _caminhos(fonte, pacote):
    try:
        for modulo in _modulos(fonte, pacote):
            partes = modulo.split(".")
            yield "/".join(partes) + ".py"
            for i in range(1, len(partes) + 1):
                yield "/".join(partes[:i]) + "/__init__.py"
    except (SyntaxError, ValueError, ImportError) as erro:
        raise Falha("não entendi as importações do vídeo") from erro


def usadas(raiz, fontes, externos):
    pacotes = defaultdict(set)
    for caminho, sha in fontes:
        pacotes[sha].add(caminho.rpartition("/")[0].replace("/", "."))
    achadas = set()
    for sha, fonte in blobs(raiz, pacotes):
        for pacote in pacotes[sha]:
            achadas.update(externos.intersection(_caminhos(fonte, pacote)))
    return achadas
