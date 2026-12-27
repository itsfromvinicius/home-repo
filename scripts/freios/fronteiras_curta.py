import ast
import posixpath
import re

from scripts.freios import fronteiras_js
from scripts.freios.fronteiras_mapa import JS, escondidos, modulos_python, nome_python
from scripts.freios.lexico import textos_e_comentarios_js, trechos_em_linhas

ASPAS = r"""(?P<aspas>['"`])(?P<alvo>[^'"`$\\\n]+)(?P=aspas)"""
IMPORTA_JS = re.compile(
    r"(?<![\w$.])(?:(?:import|require)\s*\(\s*|import\s*|(?:import|export)(?![\w$])[^'\"`;()=]*?(?<![\w$])from\s*)"
    + ASPAS
)
TROCAS_DE_EXTENSAO = {".js": (".ts", ".tsx"), ".jsx": (".tsx",), ".mjs": (".mts",), ".cjs": (".cts",)}


def _nomes_importados(no, pacote):
    if isinstance(no, ast.Import):
        return [apelido.name for apelido in no.names]
    base = no.module or ""
    if no.level:
        acima = pacote[: len(pacote) - no.level + 1]
        base = ".".join([*acima, base] if base else acima)
    return [f"{base}.{apelido.name}" for apelido in no.names]


def _modulo_de(nome, existentes):
    partes = nome.split(".")
    while partes and ".".join(partes) not in existentes:
        partes.pop()
    return ".".join(partes)


def _imports_python(caminho, texto, existentes):
    pacote = caminho.removesuffix(".py").split("/")[:-1]
    nos = [no for no in ast.walk(ast.parse(texto)) if isinstance(no, (ast.Import, ast.ImportFrom))]
    lidos = [(_modulo_de(nome, existentes), no.lineno) for no in nos for nome in _nomes_importados(no, pacote)]
    return [(destino, linha) for destino, linha in lidos if destino]


def quebras_python(ctx, caminhos, alvos, listas):
    dona, proposta = listas
    modulos = modulos_python(caminhos, {**dona, "entradas": proposta["entradas"]})
    existentes = {nome_python(c) for c in caminhos} | {
        nome_python(pasta) for pasta in ctx.pastas if pasta.split("/")[0] == "scripts"
    }
    donos = {}
    for modulo in modulos.values():
        permitidos = {nome_python(c) for c in modulo.arquivos if not c.endswith("__init__.py")}
        donos.update({nome_python(c): permitidos for c in escondidos(modulo)})
    toleradas = set(dona["toleradas"]["entrada"])
    quebras, ilegiveis = {}, []
    for caminho in alvos:
        origem = nome_python(caminho)
        try:
            achados = _imports_python(caminho, ctx.ler(ctx.arquivos[caminho]), existentes)
        except (SyntaxError, ValueError) as erro:
            ilegiveis.append((caminho, str(erro)))
            continue
        for destino, linha in sorted(achados, key=lambda item: item[1]):
            if (
                destino in donos
                and origem not in donos[destino] | {destino}
                and f"{origem} -> {destino}" not in toleradas
            ):
                quebras.setdefault((origem, destino), linha)
    return modulos, [(origem, destino, linha) for (origem, destino), linha in quebras.items()], ilegiveis


def _imports_js(texto):
    textos, comentarios = textos_e_comentarios_js(texto)
    for inicio, fim in comentarios:
        texto = texto[:inicio] + re.sub(r"[^\n]", " ", texto[inicio:fim]) + texto[fim:]
    for achado in IMPORTA_JS.finditer(texto):
        if not any(inicio <= achado.start() < fim for inicio, fim in textos):
            yield achado["alvo"], trechos_em_linhas(texto, [achado.span("alvo")])[0][0]


def _resolver(origem, alvo, arquivos):
    if not alvo.startswith("."):
        return ""
    base = posixpath.normpath(posixpath.join(posixpath.dirname(origem), alvo))
    raiz, extensao = posixpath.splitext(base)
    candidatos = [base, *(raiz + troca for troca in TROCAS_DE_EXTENSAO.get(extensao, ()))]
    candidatos += [base + e for e in JS] + [f"{base}/index{e}" for e in JS]
    return next((c for c in candidatos if c in arquivos), "")


def _quebrada(regra, origem, destino):
    casa = lambda padroes, caminho: any(re.search(padrao, caminho) for padrao in padroes)
    para = regra["to"]
    return (
        not casa(regra["from"]["pathNot"], origem)
        and casa(para["path"], destino)
        and not casa(para.get("pathNot", []), destino)
    )


def quebras_js(ctx, caminhos, alvos, listas):
    entradas, prefixos = listas[1]["entradas"], listas[0]["prefixos_js"]
    regras = fronteiras_js.configuracao(caminhos, entradas, prefixos)["forbidden"]
    regras = [regra for regra in regras if regra["name"] != "ciclo"]
    achadas = {}
    for origem in alvos:
        for destino, linha in _destinos_js(ctx, origem):
            for regra in (r for r in regras if _quebrada(r, origem, destino)):
                achadas.setdefault((origem, destino, regra["name"]), linha)
    return [(*chave, linha) for chave, linha in achadas.items()]


def _destinos_js(ctx, origem):
    texto = ctx.ler(ctx.arquivos[origem]).decode("utf-8", errors="replace")
    lidos = [(_resolver(origem, alvo, ctx.arquivos), linha) for alvo, linha in _imports_js(texto)]
    return [(destino, linha) for destino, linha in lidos if destino]
