import argparse
import ast
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

from scripts.fabrica.porteiro import caminho_seguro, parte_da_fabrica

CONSERTO = "conserto ou aperto"
AFROUXAMENTO = "afrouxamento"
SEMPRE = (
    ".github/",
    ".githooks/",
    "scripts/freios/",
    "scripts/mutar/",
    "scripts/fabrica/porteiro.py",
    "scripts/fabrica/fluxos.py",
    "scripts/fabrica/mudanca_de_fluxo.py",
    "scripts/fabrica/nivel.py",
    "scripts/fabrica/test_nivel.py",
    "docs/agents/nivel-da-regra.md",
)
ARQUIVO_COMUM = "100644"
GANCHOS_DO_UNITTEST = {"load_tests", "setUpModule", "tearDownModule"}
CASOS = {"unittest.TestCase", "TestCase"}
FUNCOES = (ast.FunctionDef, ast.AsyncFunctionDef)


class Mudanca(NamedTuple):
    nome: str
    estado: str
    modo: str
    antes: str | None
    depois: str | None


def de_teste(nome):
    pasta, _, arquivo = nome.rpartition("/")
    return pasta.startswith("scripts/") and arquivo.startswith("test_") and arquivo.endswith(".py")


def nome_ligado(importado):
    return importado.asname or importado.name.split(".")[0]


def nomes_usados(arvore):
    nomes = set()
    for no in ast.walk(arvore):
        if isinstance(no, ast.Name):
            nomes.add(no.id)
        elif isinstance(no, (*FUNCOES, ast.ClassDef)):
            nomes.add(no.name)
        elif isinstance(no, ast.alias):
            nomes.add(nome_ligado(no))
    return nomes


def valor_fixo(no, usados):
    if not isinstance(no, ast.Assign) or not all(isinstance(alvo, ast.Name) for alvo in no.targets):
        return False
    try:
        ast.literal_eval(no.value)
    except ValueError:
        return False
    return not any(alvo.id in usados for alvo in no.targets)


def caso_simples(classe):
    return not classe.decorator_list and not classe.keywords and all(ast.unparse(b) in CASOS for b in classe.bases)


def metodo_novo(no, usados):
    return isinstance(no, FUNCOES) and no.name.startswith("test") and no.name not in usados


def classe_nova(no, usados):
    return (
        no.name not in usados
        and caso_simples(no)
        and all(isinstance(item, FUNCOES) or valor_fixo(item, set()) for item in no.body)
    )


def chamada_do_unittest(no):
    return ast.unparse(no) == "if __name__ == '__main__':\n    unittest.main()"


def item_novo(no, usados):
    if isinstance(no, (ast.Import, ast.ImportFrom)):
        return not any(nome_ligado(um) in (*usados, "*") for um in no.names)
    if isinstance(no, ast.ClassDef):
        return classe_nova(no, usados)
    if isinstance(no, FUNCOES):
        return not (no.decorator_list or no.name in usados or no.name in GANCHOS_DO_UNITTEST)
    return valor_fixo(no, usados) or chamada_do_unittest(no)


def mesma_classe_crescida(antiga, nova, usados):
    if not (isinstance(antiga, ast.ClassDef) and isinstance(nova, ast.ClassDef)):
        return False
    cabecalhos = [ast.dump(ast.ClassDef(c.name, c.bases, c.keywords, [], c.decorator_list)) for c in (antiga, nova)]
    return (
        cabecalhos[0] == cabecalhos[1]
        and caso_simples(antiga)
        and so_cresceu(antiga.body, nova.body, usados, metodo_novo)
    )


def so_cresceu(antes, depois, usados, aceita):
    falta = list(antes)
    for no in depois:
        if falta and (ast.dump(falta[0]) == ast.dump(no) or mesma_classe_crescida(falta[0], no, usados)):
            falta.pop(0)
        elif not aceita(no, usados):
            return False
    return not falta


def so_somou_teste(antes, depois):
    try:
        velha, nova = ast.parse(antes), ast.parse(depois)
    except (SyntaxError, ValueError):
        return False
    return so_cresceu(velha.body, nova.body, nomes_usados(velha), item_novo)


def duvida(mudanca):
    if mudanca.nome.lower().startswith(SEMPRE):
        return "plano, classificador ou lista de travas"
    if not de_teste(mudanca.nome):
        return "código ou regra: o diff não prova que é conserto ou aperto"
    if mudanca.estado not in ("A", "M") or mudanca.modo != ARQUIVO_COMUM:
        return "teste apagado, movido ou com o tipo do arquivo trocado"
    if mudanca.depois is None or (mudanca.estado, mudanca.antes) == ("M", None):
        return "não consegui ler o teste"
    if not so_somou_teste(mudanca.antes or "", mudanca.depois):
        return "o diff faz mais do que somar teste"
    return None


def da_regra(nome):
    return parte_da_fabrica(nome) or nome.lower().startswith(SEMPRE)


def classificar(mudancas):
    if not mudancas:
        return AFROUXAMENTO, ["diff vazio ou ilegível"]
    if not any(da_regra(um.nome) for um in mudancas):
        return None, []
    duvidas = [f"{caminho_seguro(um.nome)}: {motivo}" for um in mudancas if (motivo := duvida(um))]
    if duvidas:
        return AFROUXAMENTO, duvidas
    return CONSERTO, [f"{caminho_seguro(um.nome)}: só soma teste" for um in mudancas]


def git(pasta, *args):
    return subprocess.run(["git", "-C", str(pasta), *args], capture_output=True, check=True).stdout


def texto(pasta, objeto):
    try:
        return git(pasta, "cat-file", "blob", objeto).decode("utf-8")
    except (subprocess.CalledProcessError, UnicodeDecodeError):
        return None


def ler_diff(base, head, pasta="."):
    saida = git(pasta, "diff", "--raw", "-z", "--no-renames", "--no-abbrev", f"{base}...{head}")
    campos = saida.decode("utf-8", "surrogateescape").split("\0")
    mudancas = []
    for meta, nome in zip(campos[::2], campos[1::2], strict=False):
        _, modo, antigo, novo, estado = meta.split()
        lido = de_teste(nome)
        antes, depois = (texto(pasta, um) if lido else None for um in (antigo, novo))
        mudancas.append(Mudanca(nome, estado, modo, antes, depois))
    return mudancas


def anotacao(nivel, motivos):
    if nivel is None:
        return "Nível da regra (sombra): não se aplica, o diff não toca regra da Fábrica.\n"
    linhas = [f"Nível da regra (sombra): **{nivel}**", "", "Não libera, não bloqueia e não muda etiqueta.", ""]
    return "\n".join(linhas + [f"- {motivo}" for motivo in motivos]) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m scripts.fabrica.nivel")
    parser.add_argument("base")
    parser.add_argument("head")
    parser.add_argument("--pasta", default=".")
    parser.add_argument("--resumo", help="arquivo que recebe a anotação além da tela")
    args = parser.parse_args(argv)
    try:
        nivel, motivos = classificar(ler_diff(args.base, args.head, args.pasta))
    except (OSError, ValueError, subprocess.CalledProcessError) as erro:
        nivel, motivos = AFROUXAMENTO, [f"não consegui ler o diff ({type(erro).__name__})"]
    saida = anotacao(nivel, motivos)
    sys.stdout.buffer.write(saida.encode("utf-8"))
    if args.resumo:
        with Path(args.resumo).open("a", encoding="utf-8") as arquivo:
            arquivo.write(saida)


if __name__ == "__main__":
    main()
