import argparse
import ast
import json
import posixpath
import re
import subprocess
import sys
import textwrap
from dataclasses import asdict, dataclass

MODOS_COMUNS = {"100644", "100755"}
ESTADOS_COMPLETOS = {"R": "renome", "D": "exclusão", "C": "cópia", "T": "troca de tipo"}
CONFIGURACAO = {"__init__.py", "__main__.py", "conftest.py", "setup.py", "sitecustomize.py", "usercustomize.py"}
CARGAS = {"import_module": 0, "__import__": 0, "run_module": 0, "run_path": 0, "spec_from_file_location": 1}
LISTAGENS = {"glob", "rglob", "iterdir", "listdir", "scandir"}
CODIGO = (".py", ".ts", ".mts", ".js", ".mjs", ".cjs", ".sh")
CAMINHO = re.compile(r"[\w./-]+\.(?:py|ts|mts|js|mjs|cjs|sh)\b")
PARA_CIMA = re.compile(r"^(?:(?:\.\.)?/)+")
PONTUADO = re.compile(r"\bscripts(?:\.\w+)+")
PARENTESES = re.compile(r"\(([\w.]+)\)")
NAO_CARREGOU = "unittest.loader._FailedTest."


@dataclass(frozen=True)
class Selecao:
    completa: bool
    motivos: list
    testes: list
    escapes: list


@dataclass(frozen=True)
class Mudanca:
    estado: str
    modos: tuple
    caminhos: tuple


def _git(raiz, *args, entrada=None):
    comando = ["git", "-c", "core.quotepath=off", "-C", str(raiz), *args]
    return subprocess.run(comando, input=entrada, capture_output=True, check=True).stdout


def _mudancas(raiz, base, cabeca):
    saida = _git(raiz, "diff", "--raw", "-z", "-M", "--no-abbrev", base, cabeca, "--")
    campos = iter(saida.decode("utf-8", errors="replace").split("\0"))
    mudancas = []
    for cabecalho in filter(None, campos):
        antes, depois, _, _, estado = cabecalho[1:].split(" ")
        caminhos = [next(campos)]
        if estado[0] in "RC":
            caminhos.append(next(campos))
        mudancas.append(Mudanca(estado[0], (antes, depois), tuple(caminhos)))
    return mudancas


def _fontes(raiz, ref):
    saida = _git(raiz, "ls-tree", "-r", "-z", ref).decode("utf-8", errors="replace")
    shas = {}
    for registro in filter(None, saida.split("\0")):
        cabecalho, caminho = registro.split("\t", 1)
        _, tipo, sha = cabecalho.split(" ")
        if tipo == "blob" and caminho.endswith(CODIGO):
            shas[caminho] = sha
    lote = _git(raiz, "cat-file", "--batch", entrada="".join(f"{s}\n" for s in shas.values()).encode())
    fontes, inicio = {}, 0
    for caminho in shas:
        fim = lote.index(b"\n", inicio)
        tamanho = int(lote[inicio:fim].split()[2])
        fontes[caminho] = lote[fim + 1 : fim + 1 + tamanho]
        inicio = fim + tamanho + 2
    return fontes


def _sufixos(partes):
    return (".".join(partes[i:]) for i in range(len(partes)))


def _indice(arquivos):
    modulos, caminhos = {}, {}
    for arquivo in arquivos:
        if arquivo.endswith(".py"):
            partes = arquivo.removesuffix(".py").split("/")
            if partes[-1] == "__init__":
                partes = partes[:-1]
            for nome in _sufixos(partes):
                modulos.setdefault(nome, set()).add(arquivo)
        pedacos = arquivo.split("/")
        for i in range(len(pedacos)):
            caminhos.setdefault("/".join(pedacos[i:]), set()).add(arquivo)
    caminhos.pop("__init__.py", None)
    return modulos, caminhos


def _importados(no, pasta):
    if isinstance(no, ast.Import):
        return [apelido.name for apelido in no.names]
    base = no.module.split(".") if no.module else []
    if no.level:
        partes = pasta.split("/") if pasta else []
        base = [*partes[: len(partes) - no.level + 1], *base]
    modulo = ".".join(base)
    return [modulo, *(".".join([*base, apelido.name]) for apelido in no.names)]


def _nome_chamado(no):
    return getattr(no.func, "id", getattr(no.func, "attr", ""))


def _carga_sem_nome_fixo(no):
    posicao = CARGAS.get(_nome_chamado(no))
    if posicao is None:
        return False
    alvo = no.args[posicao] if len(no.args) > posicao else None
    texto = getattr(alvo, "value", None)
    return not isinstance(texto, str) or texto.startswith(".")


def _citados(texto, indice):
    modulos, caminhos = indice
    alvos = set()
    for citado in CAMINHO.findall(texto):
        alvos |= caminhos.get(PARA_CIMA.sub("", posixpath.normpath(citado)), set())
    for citado in PONTUADO.findall(texto):
        alvos |= modulos.get(f"{citado}.__main__", set())
        partes = citado.split(".")
        while partes and ".".join(partes) not in modulos:
            partes.pop()
        if len(partes) > 1:
            alvos |= modulos[".".join(partes)]
    return alvos


def _codigo_no_texto(texto):
    if "import " not in texto:
        return None
    try:
        return ast.parse(textwrap.dedent(texto))
    except (SyntaxError, ValueError):
        return None


def _referencias(arquivo, arvore, indice):
    pasta = posixpath.dirname(arquivo)
    alvos, dinamico = set(), False
    for no in ast.walk(arvore):
        if isinstance(no, (ast.Import, ast.ImportFrom)):
            for nome in _importados(no, pasta):
                alvos |= indice[0].get(nome, set())
        elif isinstance(no, ast.Call):
            lista_pasta = _eh_teste(arquivo) and _nome_chamado(no) in LISTAGENS
            dinamico = dinamico or lista_pasta or _carga_sem_nome_fixo(no)
        elif isinstance(no, ast.Constant) and isinstance(no.value, str):
            alvos |= _citados(no.value, indice)
            if codigo := _codigo_no_texto(no.value):
                citados, carrega = _referencias(arquivo, codigo, indice)
                alvos, dinamico = alvos | citados, dinamico or carrega
    return alvos, dinamico


def _pacotes(arquivo, arquivos):
    partes = arquivo.split("/")[:-1]
    iniciais = ("/".join([*partes[: i + 1], "__init__.py"]) for i in range(len(partes)))
    return {inicial for inicial in iniciais if inicial in arquivos}


def _grafo(fontes):
    indice = _indice(fontes)
    grafo, dinamicos, ilegiveis = {}, set(), []
    for arquivo, fonte in fontes.items():
        if not arquivo.endswith(".py"):
            alvos = _citados(fonte.decode("utf-8", errors="replace"), indice)
            grafo[arquivo] = alvos.union(*(_pacotes(a, fontes) for a in alvos))
            continue
        try:
            arvore = ast.parse(fonte)
        except (SyntaxError, ValueError):
            ilegiveis.append(arquivo)
            continue
        alvos, dinamico = _referencias(arquivo, arvore, indice)
        grafo[arquivo] = alvos.union(*(_pacotes(a, fontes) for a in {arquivo, *alvos}))
        if dinamico:
            dinamicos.add(arquivo)
    return grafo, dinamicos, ilegiveis


def _alcance(teste, grafo):
    vistos, fila = {teste}, [teste]
    while fila:
        novos = grafo.get(fila.pop(), set()) - vistos
        vistos |= novos
        fila.extend(novos)
    return vistos


def _eh_teste(arquivo):
    return arquivo.endswith(".py") and posixpath.basename(arquivo).startswith("test")


def _duvida(mudanca):
    caminho = mudanca.caminhos[-1]
    if mudanca.estado in ESTADOS_COMPLETOS:
        return f"{ESTADOS_COMPLETOS[mudanca.estado]}: {' -> '.join(mudanca.caminhos)}"
    if mudanca.estado not in ("A", "M"):
        return f"estado {mudanca.estado}: {caminho}"
    antes, depois = mudanca.modos
    if depois not in MODOS_COMUNS or (mudanca.estado == "M" and antes != depois):
        return f"modo de arquivo: {caminho}"
    if not caminho.endswith(".py"):
        return f"arquivo que não é Python: {caminho}"
    if posixpath.basename(caminho) in CONFIGURACAO:
        return f"configuração ou entrada de pacote: {caminho}"
    return None


def _escapes(falhas, testes, escolhidos):
    escapes = []
    for falha in falhas:
        achado = PARENTESES.search(falha)
        nome = achado[1] if achado else falha.removesuffix(".py").replace("/", ".")
        nome = nome.removeprefix(NAO_CARREGOU)
        donos = [t for t in testes if f"{nome}.".startswith(f"{t.removesuffix('.py').replace('/', '.')}.")]
        if not donos or not set(donos) <= escolhidos:
            escapes.append(falha)
    return escapes


def calcular(raiz, base, cabeca, falhas=()):
    mudancas = _mudancas(raiz, base, cabeca)
    fontes = _fontes(raiz, cabeca)
    grafo, dinamicos, ilegiveis = _grafo(fontes)
    testes = sorted(a for a in fontes if _eh_teste(a))
    alcances = {t: _alcance(t, grafo) for t in testes}
    motivos = [f"erro de sintaxe: {a}" for a in ilegiveis]
    motivos += [duvida for m in mudancas if (duvida := _duvida(m))]
    if not mudancas:
        motivos.append("nenhum arquivo mudado")
    mudados = {m.caminhos[-1] for m in mudancas}
    if not motivos:
        alcancados = set().union(*alcances.values())
        motivos = [f"nenhum teste alcança: {a}" for a in sorted(mudados - alcancados)]
    if motivos:
        return Selecao(True, motivos, testes, [])
    escolhidos = {t for t, alcance in alcances.items() if alcance & (mudados | dinamicos)}
    return Selecao(False, [], sorted(escolhidos), _escapes(falhas, testes, escolhidos))


def main(argumentos=None):
    parser = argparse.ArgumentParser(description="Calcula, sem rodar nada, os testes que uma seleção escolheria.")
    parser.add_argument("base")
    parser.add_argument("cabeca")
    parser.add_argument("--falhas", help="arquivo com um teste que falhou na execução completa por linha")
    parser.add_argument("--raiz", default=".")
    opcoes = parser.parse_args(argumentos)
    try:
        falhas = []
        if opcoes.falhas:
            with open(opcoes.falhas, encoding="utf-8") as arquivo:
                falhas = [linha.strip() for linha in arquivo if linha.strip()]
        selecao = calcular(opcoes.raiz, opcoes.base, opcoes.cabeca, falhas)
    except (OSError, subprocess.CalledProcessError) as erro:
        detalhe = getattr(erro, "stderr", None)
        print(detalhe.decode("utf-8", errors="replace") if detalhe else erro, file=sys.stderr)
        return 2
    print(json.dumps(asdict(selecao), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
