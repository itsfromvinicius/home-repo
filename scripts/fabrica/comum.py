import json
import subprocess


class Recusa(Exception):
    pass


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True, encoding="utf-8", errors="replace", check=True).stdout


def gh(caminho, *args, entrada=None):
    comando = ["gh", "api", caminho, *args]
    saida = subprocess.run(comando, capture_output=True, text=True, encoding="utf-8", input=entrada, check=True).stdout
    return json.loads(saida) if saida.strip() else None


def paginas(caminho):
    return [item for pagina in gh(caminho, "--paginate", "--slurp") for item in pagina]


def saida(ambiente, **campos):
    with open(ambiente["GITHUB_OUTPUT"], "a", encoding="utf-8") as arquivo:
        arquivo.writelines(f"{nome}={valor}\n" for nome, valor in campos.items())
