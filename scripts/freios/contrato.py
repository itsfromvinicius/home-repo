import ast
import re

from scripts.freios.contexto import Achado
from scripts.freios.git import git, ponto_de_comparacao

ID = "contrato"
TITULO = "O fluxo que está na main manda toda variável nova que o código exige"
CONSERTO = "Aceite a falta da variável (os.environ.get no Python, process.env no TypeScript) até o fluxo novo chegar à main e aos ramos."
FLUXOS = ".github/workflows"
AMBIENTES = {"environ", "ambiente", "env"}
DO_ACTIONS = re.compile(r"(GITHUB|RUNNER)_|(CI|HOME|PATH)$")
EXIGE_NO_TS = re.compile(r"""\brequired\(["'](\w+)["']\)""")
TOLERA = re.compile(r"""\.get\(\s*["'](\w+)["']""")
TESTE = re.compile(r"(^|/)(test_|apoio)|\.test\.ts$")


def _nome_do_ambiente(no):
    return getattr(no, "attr", getattr(no, "id", None)) in AMBIENTES


def _lidas(no):
    for parte in ast.walk(no):
        if isinstance(parte, ast.Subscript) and isinstance(parte.ctx, ast.Load) and _nome_do_ambiente(parte.value):
            if isinstance(parte.slice, ast.Constant) and isinstance(parte.slice.value, str):
                yield parte.slice.value


def exigidas(caminho, texto):
    if not caminho.endswith(".py"):
        return {"": set(EXIGE_NO_TS.findall(texto))}
    por_dono = {"": set()}
    try:
        corpo = ast.parse(texto).body
    except SyntaxError:
        return por_dono
    for no in corpo:
        por_dono.setdefault(getattr(no, "name", ""), set()).update(_lidas(no))
    return por_dono


def novas(caminho, antes, agora):
    velhas = exigidas(caminho, antes)
    de_antes = set().union(TOLERA.findall(agora), *velhas.values())
    de_agora = set().union(*(nomes for dono, nomes in exigidas(caminho, agora).items() if dono in velhas))
    return sorted(nome for nome in de_agora - de_antes if not DO_ACTIONS.match(nome))


def _fluxos(raiz, ref):
    nomes = git(raiz, "ls-tree", "--name-only", ref, f"{FLUXOS}/").decode("utf-8").split()
    return {nome: git(raiz, "show", f"{ref}:{nome}").decode("utf-8") for nome in nomes}


def _chamada(caminho):
    chamada = re.escape(caminho)
    if caminho.endswith(".py"):
        modulo = re.escape(caminho[:-3].replace("/", "."))
        chamada = rf"(?:{modulo}|\bpython3?\b[^\n;|&]*[\s/\"']{chamada})"
    return chamada + r"(?![\w.])"


def _mudados(ctx, ponto):
    saida = git(ctx.raiz, "diff", "--cached", "--name-only", "--diff-filter=M", "-z", ponto, "--", "*.py", "*.ts")
    caminhos = set(saida.decode("utf-8").split("\0"))
    return [e for e in ctx.alvos if e.caminho in caminhos and not TESTE.search(e.caminho)]


def verificar(ctx):
    ponto = ponto_de_comparacao(ctx.raiz, ctx.base)
    if not any(caminho.startswith(f"{FLUXOS}/") for caminho in ctx.arquivos):
        return []
    if ponto is None:
        ctx.avisos.append(f"contrato: sem a base {ctx.base}, não sei o que os fluxos da main mandam")
        return []
    pedidos = {}
    for entrada in _mudados(ctx, ponto):
        antes = git(ctx.raiz, "show", f"{ponto}:{entrada.caminho}").decode("utf-8", errors="replace")
        pedidos[entrada.caminho] = novas(entrada.caminho, antes, ctx.texto(entrada) or "")
    fluxos = _fluxos(ctx.raiz, ctx.base) if any(pedidos.values()) else {}
    return [
        Achado(ID, caminho, f"exige {nome}, que {fluxo} da main não manda")
        for caminho, nomes in pedidos.items()
        for nome in nomes
        for fluxo, texto in fluxos.items()
        if re.search(_chamada(caminho), texto) and not re.search(rf"\b{nome}\b *[:=]", texto)
    ]
