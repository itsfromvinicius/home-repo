import json
import posixpath
import re
from collections import defaultdict
from dataclasses import dataclass

from scripts.freios.fronteiras_mapa import JS, RAIZ_PYTHON, entradas_js, modulos_python, pastas_js
from scripts.poda.referencia import Recusa, candidatos_de_caminho
from scripts.poda.texto import afirmacoes

MAPA = "scripts/freios/fronteiras.json"
TOKEN = re.compile(r"[\w.-]+(?:/[\w.-]+)*")


@dataclass(frozen=True)
class Fonte:
    arquivo: str
    fronteira: str
    consumidores: tuple


@dataclass(frozen=True)
class Sobreposicao:
    arquivos: tuple
    linhas: int
    canonica: str


def _modulo(mapa, arquivo):
    entradas = mapa.get("entradas", {})
    if arquivo.endswith(".py") and arquivo.startswith(f"{RAIZ_PYTHON}/"):
        lista = {"prefixos": mapa.get("prefixos", {}), "entradas": entradas}
        return next(((m.pasta, m.entradas) for m in modulos_python([arquivo], lista).values()), None)
    if arquivo.endswith(JS):
        prefixos = mapa.get("prefixos_js", {})
        pasta = next((m for m, inicios in prefixos.items() if arquivo.startswith(tuple(inicios))), None)
        pasta = pasta or next(iter(pastas_js([arquivo])), None)
        return (pasta, entradas_js(pasta, entradas, prefixos)) if pasta else None
    return None


def _fronteira(mapa, arquivo):
    if mapa is None:
        return f"inconclusivo, sem {MAPA}"
    modulo = _modulo(mapa, arquivo)
    if modulo is None:
        return "inconclusivo, o mapa dos freios não tem módulo para este arquivo"
    pasta, entradas = modulo
    return f"módulo {pasta}, {'entrada pública' if arquivo in entradas else 'não é entrada pública'}"


def _importacao(arquivo):
    if not arquivo.endswith(".py"):
        return None
    modulo = arquivo.removesuffix(".py").removesuffix("/__init__").replace("/", ".")
    pacote, _, nome = modulo.rpartition(".")
    depois = r"(?!\.?\w)" if arquivo.endswith("/__init__.py") else r"(?!\w)"
    padrao = rf"(?<![\w.]){re.escape(modulo)}{depois}"
    if pacote:
        padrao += rf"|from {re.escape(pacote)} import (?:\([^)]*|[^#\n(]*)(?<![\w.]){re.escape(nome)}(?!\w)"
    return re.compile(padrao)


def _cita(origem, linhas, arquivo):
    return any(
        arquivo in candidatos_de_caminho(origem, t.rstrip(".")) for linha in linhas for t in TOKEN.findall(linha)
    )


def _consumidores(arvore, arquivo):
    nome = posixpath.basename(arquivo)
    importacao = _importacao(arquivo)
    termos = [nome, posixpath.basename(arquivo.removesuffix(".py").removesuffix("/__init__"))] if importacao else [nome]
    por_origem = defaultdict(list)
    for origem, linha in arvore.linhas_com(termos):
        if origem != arquivo:
            por_origem[origem].append(linha)
    return tuple(
        origem
        for origem, linhas in sorted(por_origem.items())
        if _cita(origem, linhas, arquivo) or (importacao and importacao.search(arvore.texto_agora(origem) or ""))
    )


def _guias_do_repo(arvore):
    textos = {c: arvore.texto_agora(c) for c in sorted(arvore.arquivos_agora) if c.lower().endswith(".md")}
    return {c: {frase for _, frase in afirmacoes(t)} for c, t in textos.items() if t is not None}


def _canonica(arvore, arquivos):
    citacoes = {a: len(_consumidores(arvore, a)) for a in arquivos}
    maior = max(citacoes.values())
    primeiras = [a for a, total in citacoes.items() if total == maior]
    return primeiras[0] if len(primeiras) == 1 else ""


def _sobreposicoes(arvore, lidos):
    guias = _guias_do_repo(arvore)
    grupos = defaultdict(set)
    for recebido in (c for c in lidos if c in guias):
        for frase in guias[recebido]:
            onde = tuple(c for c, frases in guias.items() if frase in frases)
            if len(onde) > 1:
                grupos[onde].add(frase)
    return tuple(Sobreposicao(onde, len(f), _canonica(arvore, onde)) for onde, f in sorted(grupos.items()))


def _texto(valor):
    return isinstance(valor, str)


def _lista_de_textos(valor):
    return isinstance(valor, list) and all(map(_texto, valor))


FORMATO = {"prefixos": _texto, "prefixos_js": _lista_de_textos, "entradas": _lista_de_textos}


def _secao_valida(secao, valido):
    return isinstance(secao, dict) and all(map(valido, secao.values()))


def _ler_mapa(texto):
    try:
        mapa = json.loads(texto)
    except (ValueError, RecursionError) as erro:
        raise Recusa(f"{MAPA}: mapa inválido, não é JSON ({erro})") from erro
    if isinstance(mapa, dict) and all(_secao_valida(mapa.get(nome, {}), ok) for nome, ok in FORMATO.items()):
        return mapa
    raise Recusa(f"{MAPA}: mapa inválido, formato inesperado")


def mapear(arvore, frente, lidos):
    texto = arvore.texto_agora(MAPA)
    mapa = None if texto is None else _ler_mapa(texto)
    fontes = tuple(Fonte(a, _fronteira(mapa, a), _consumidores(arvore, a)) for a in frente)
    return fontes, _sobreposicoes(arvore, lidos)
