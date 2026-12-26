import re
import subprocess
from pathlib import Path, PurePosixPath

PYTHON = {".py"}
JS = {".js", ".mjs", ".cjs", ".ts", ".mts"}
SEM_COBERTURA = {".sh", ".ps1", ".bash", ".go", ".rs", ".jsx", ".tsx"}
TRECHO = re.compile(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@")


def git(raiz, *args, env=None, entrada=None):
    comando = ["git", "-c", "core.quotepath=off", "-C", str(raiz), *args]
    opcoes = {"capture_output": True, "check": True, "text": True, "encoding": "utf-8", "errors": "replace"}
    return subprocess.run(comando, env=env, input=entrada, **opcoes).stdout


def base_comum(raiz, base):
    return git(raiz, "merge-base", base, "HEAD").strip()


def eh_teste(caminho):
    nome = PurePosixPath(caminho).name
    comeco = ("test_", "test-", "apoio_de_teste")
    return nome.startswith(comeco) or ".test." in nome or ".spec." in nome or nome == "conftest.py"


def ler_trechos(diff):
    linhas, arquivo, no_cabecalho = {}, None, False
    for linha in diff.split("\n"):
        if linha.startswith("diff --git "):
            arquivo, no_cabecalho = None, True
        elif no_cabecalho and linha.startswith("+++ b/"):
            arquivo = linha[6:].rstrip("\t")
        achado = TRECHO.match(linha)
        if achado:
            no_cabecalho = False
            inicio, quantas = int(achado[1]), int(achado[2] or 1)
            if arquivo and quantas:
                linhas.setdefault(arquivo, set()).update(range(inicio, inicio + quantas))
    return linhas


def novos(raiz):
    saida = git(raiz, "ls-files", "--others", "--exclude-standard", "-z")
    return [caminho for caminho in saida.split("\0") if caminho]


def linhas_mudadas(raiz, base):
    opcoes = ("-U0", "-M", "--no-ext-diff", "--no-color", "--diff-filter=d", "--src-prefix=a/", "--dst-prefix=b/")
    linhas = ler_trechos(git(raiz, "diff", *opcoes, base, "--"))
    for caminho in novos(raiz):
        arquivo = Path(raiz, caminho)
        if arquivo.is_file() and not arquivo.is_symlink():
            total = len(arquivo.read_bytes().splitlines())
            if total:
                linhas[caminho] = set(range(1, total + 1))
    return linhas


def intervalos(linhas):
    pares = []
    for linha in sorted(linhas):
        if pares and linha == pares[-1][1] + 1:
            pares[-1][1] = linha
        else:
            pares.append([linha, linha])
    return [(inicio, fim) for inicio, fim in pares]
