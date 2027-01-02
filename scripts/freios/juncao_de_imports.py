import ast
import io
import subprocess
import tempfile
import tokenize
from pathlib import Path

from scripts.freios.listas_juntadas import CODIGO, juntado
from scripts.freios.prova_da_fabrica import EMAIL_DA_FABRICA

SEGUNDOS = 60


def rodar(pasta, *args, aceitos=(0,)):
    feito = subprocess.run(["git", "-C", pasta, *args], capture_output=True, check=False, timeout=SEGUNDOS)
    if feito.returncode not in aceitos:
        raise subprocess.CalledProcessError(feito.returncode, args[0])
    return feito.stdout.decode("utf-8")


def conflitos_e_arvore(pasta, anterior, trazido):
    comando = ("merge-tree", "--write-tree", "--name-only", "--no-messages", "-z", anterior, trazido)
    arvore, *nomes = rodar(pasta, *comando, aceitos=(1,)).split("\0")
    return arvore, [nome for nome in nomes if nome]


def separar(texto):
    if tokenize.detect_encoding(io.BytesIO(texto.encode("utf-8")).readline)[0] != "utf-8":
        raise ValueError("o arquivo declara outra codificação")
    arvore = ast.parse(texto)
    linhas = texto.split("\n")
    nomes, fora = set(), set()
    for no in arvore.body:
        if not isinstance(no, (ast.Import, ast.ImportFrom)):
            continue
        if no.col_offset or len(linhas[no.end_lineno - 1].encode()) != no.end_col_offset:
            raise ValueError("import divide a linha com outro código")
        origem = (no.module, no.level) if isinstance(no, ast.ImportFrom) else (None, 0)
        nomes |= {(*origem, um.name, um.asname) for um in no.names}
        fora |= set(range(no.lineno - 1, no.end_lineno))
    return nomes, "\n".join(linha for numero, linha in enumerate(linhas) if numero not in fora)


def juntar_o_resto(pasta, lados):
    with tempfile.TemporaryDirectory() as temporaria:
        arquivos = [Path(temporaria) / str(numero) for numero in range(3)]
        for arquivo, texto in zip(arquivos, lados):
            arquivo.write_bytes(texto.encode("utf-8"))
        return rodar(pasta, "merge-file", "-p", *map(str, arquivos))


def nomes_ligados(nomes):
    return [asname or nome.split(".")[0] for _, _, nome, asname in nomes if nome != "*"]


def so_os_imports(pasta, versoes):
    base, anterior, trazido, junto = (separar(rodar(pasta, "cat-file", "blob", versao)) for versao in versoes)
    esperados = (trazido[0] | (anterior[0] - base[0])) - (base[0] - anterior[0])
    ligados = nomes_ligados(junto[0])
    if junto[0] != esperados or len(ligados) != len(set(ligados)):
        return False
    resto = juntar_o_resto(pasta, (anterior[1], base[1], trazido[1]))
    return ast.dump(ast.parse(resto)) == ast.dump(ast.parse(junto[1]))


def modo_de(pasta, commit, nome):
    return rodar(pasta, "ls-tree", commit, "--", nome).split(" ", 1)[0]


def da_fabrica(pasta, head):
    return rodar(pasta, "show", "-s", "--format=%ae %ce", head).split() == [EMAIL_DA_FABRICA] * 2


def so_somou_a_lista(pasta, nome, versoes):
    if not nome.startswith("scripts/") or Path(nome).suffix not in CODIGO:
        return False
    base, anterior, trazido, junto = (rodar(pasta, "cat-file", "blob", versao) for versao in versoes)
    return juntado(nome, [lado.encode("utf-8") for lado in (anterior, base, trazido)]) == junto


def so_juntou_os_lados(pasta, anterior, trazido, head):
    try:
        if not da_fabrica(pasta, head):
            return False
        arvore, conflitos = conflitos_e_arvore(pasta, anterior, trazido)
        mudados = rodar(pasta, "diff", "--name-only", "--no-renames", "--no-ext-diff", "-z", arvore, head)
        if not conflitos or set(mudados.split("\0")) - {""} - set(conflitos):
            return False
        base = rodar(pasta, "merge-base", anterior, trazido).strip()
        commits = (base, anterior, trazido, head)
        for nome in conflitos:
            versoes = [f"{um}:{nome}" for um in commits]
            if len({modo_de(pasta, um, nome) for um in commits}) != 1:
                return False
            if so_somou_a_lista(pasta, nome, versoes):
                continue
            if not nome.endswith(".py") or not so_os_imports(pasta, versoes):
                return False
        return True
    except (OSError, subprocess.SubprocessError, SyntaxError, ValueError):
        return False
