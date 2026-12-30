import ast
from dataclasses import dataclass

from scripts.freios.orcamento import tokens

FUNCOES = (ast.FunctionDef, ast.AsyncFunctionDef)
DEFINICOES = FUNCOES + (ast.ClassDef,)
IMPORTS = (ast.Import, ast.ImportFrom)
ESCOPOS = FUNCOES + (ast.Lambda,)


@dataclass(frozen=True)
class Bloco:
    nome: str
    inicio: int
    fim: int
    linhas: int
    tokens: int
    usa: frozenset = frozenset()
    junto: frozenset = frozenset()
    afim: frozenset = frozenset()
    fica: bool = False
    importa: bool = False
    partes: tuple = ()
    indice: int = 0


def cortar(dados):
    posicoes = [0]
    for linha in dados.splitlines(keepends=True):
        posicoes.append(posicoes[-1] + len(linha))
    return posicoes


def trecho(dados, posicoes, primeira, depois):
    inicio, fim = posicoes[primeira], posicoes[depois]
    return {"inicio": inicio, "fim": fim, "linhas": depois - primeira, "tokens": tokens(dados[:fim]) - tokens(dados[:inicio])}


def _nomes_definidos(no):
    if isinstance(no, DEFINICOES):
        return [no.name]
    if isinstance(no, ast.Assign):
        alvos = no.targets
    elif isinstance(no, ast.AnnAssign):
        alvos = [no.target]
    else:
        return []
    partes = [a for alvo in alvos for a in (alvo.elts if isinstance(alvo, ast.Tuple) else [alvo])]
    return [a.id for a in partes] if all(isinstance(a, ast.Name) for a in partes) else []


def _ligado_por(no):
    if isinstance(no, DEFINICOES):
        return [no.name]
    if isinstance(no, ast.alias):
        return [(no.asname or no.name).split(".")[0]]
    if isinstance(no, ast.Name) and isinstance(no.ctx, ast.Store):
        return [no.id]
    return []


def _ligados_fora_de_definicao(nos):
    soltos = [n for n in nos if not isinstance(n, IMPORTS) and not _nomes_definidos(n)]
    return {nome for no in soltos for filho in ast.walk(no) for nome in _ligado_por(filho)}


def _globais(no):
    return {nome for filho in ast.walk(no) if isinstance(filho, ast.Global) for nome in filho.names}


def _locais(funcao):
    argumentos = {a.arg for a in ast.walk(funcao.args) if isinstance(a, ast.arg)}
    corpo = funcao.body if isinstance(funcao.body, list) else [funcao.body]
    ligados = {nome for no in corpo for filho in ast.walk(no) for nome in _ligado_por(filho)}
    return (argumentos | ligados) - _globais(funcao)


def _usados(no, locais=frozenset()):
    if isinstance(no, ast.Name):
        return set() if no.id in locais else {no.id}
    if isinstance(no, ESCOPOS):
        locais = locais | _locais(no)
    return {nome for filho in ast.iter_child_nodes(no) for nome in _usados(filho, locais)}


def _por_linha(nos):
    grupos = []
    for no in nos:
        primeira = min([no.lineno] + [d.lineno for d in getattr(no, "decorator_list", [])])
        if grupos and primeira <= grupos[-1][-1].end_lineno:
            grupos[-1].append(no)
        else:
            grupos.append([no])
    return grupos


def _partes(dados, posicoes, no):
    partes = []
    anterior = no.lineno
    for filho in getattr(no, "body", []):
        nome = getattr(filho, "name", f"linhas {filho.lineno}-{filho.end_lineno}")
        partes.append((nome, trecho(dados, posicoes, anterior, filho.end_lineno)["tokens"]))
        anterior = filho.end_lineno
    return tuple(partes)


def _rotulo(grupo):
    nomes = [n for no in grupo for n in _nomes_definidos(no)]
    classe = "class " if isinstance(grupo[0], ast.ClassDef) else ""
    return classe + ", ".join(nomes)


def _presos(usos, soltos, donos):
    presos = {i for i, nomes in enumerate(usos) if nomes & soltos}
    presos |= {donos[n] for n in soltos if n in donos}
    while True:
        novos = {i for i, nomes in enumerate(usos) if any(donos.get(n) in presos for n in nomes)} - presos
        if not novos:
            return presos
        presos |= novos


def _ancoras(grupos, usos, donos):
    definem = [any(_nomes_definidos(n) for n in g) for g in grupos]
    de_fora = {donos[n] for i, nomes in enumerate(usos) if not definem[i] for n in nomes if n in donos}
    entre_si = {donos[n] for i, nomes in enumerate(usos) if definem[i] for n in nomes if donos.get(n, i) != i}
    return de_fora - entre_si


def blocos(dados):
    nos = ast.parse(dados).body
    posicoes = cortar(dados)
    grupos = _por_linha(nos)
    donos = {nome: i for i, g in enumerate(grupos) for no in g for nome in _nomes_definidos(no)}
    usos = [set().union(*[_usados(no) | _globais(no) for no in g]) for g in grupos]
    presos = _presos(usos, _ligados_fora_de_definicao(nos), donos) | _ancoras(grupos, usos, donos)
    saida = []
    primeira = 0
    for i, grupo in enumerate(grupos):
        depois = len(posicoes) - 1 if i == len(grupos) - 1 else grupo[-1].end_lineno
        nome = _rotulo(grupo)
        saida.append(Bloco(
            nome, **trecho(dados, posicoes, primeira, depois),
            usa=frozenset(donos[n] for n in usos[i] if donos.get(n, i) != i) if nome else frozenset(),
            junto=frozenset(donos[n] for no in grupo for n in _globais(no) if donos.get(n, i) != i),
            fica=not nome or i in presos, importa=isinstance(grupo[0], IMPORTS),
            partes=_partes(dados, posicoes, grupo[0]), indice=i,
        ))
        primeira = depois
    return saida


def classes_de_teste(dados, destinos):
    vao = []
    for no in ast.parse(dados).body:
        if isinstance(no, ast.ClassDef):
            citados = {getattr(f, "attr", getattr(f, "id", None)) for f in ast.walk(no)}
            arquivos = {destinos[nome] for nome in citados if nome in destinos}
            if len(arquivos) == 1 and None not in arquivos:
                vao.append((no.name, arquivos.pop()))
    return vao
