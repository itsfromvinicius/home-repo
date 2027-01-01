import base64
import json
import subprocess

LISTA = ".github/caminhos-sensiveis.json"
EM_QUALQUER_PASTA = "**/"
TUDO = ("**/*",)


class ListaNaoLida(ValueError):
    pass


def _entrada_vale(entrada):
    if not isinstance(entrada, str) or entrada != entrada.strip():
        return False
    resto = entrada.removeprefix(EM_QUALQUER_PASTA)
    if resto != entrada and "/" in resto:
        return False
    trechos = resto.removesuffix("/").split("/")
    return not {"", ".", ".."} & set(trechos) and not set(resto) & set("*?\\")


def ler_lista(texto):
    try:
        entradas = json.loads(texto)
    except ValueError:
        return TUDO
    if not isinstance(entradas, list) or not all(map(_entrada_vale, entradas)):
        return TUDO
    return tuple(entradas)


def ler_resposta(dados):
    if not isinstance(dados, dict) or dados.get("encoding") != "base64":
        return TUDO
    return ler_lista(base64.b64decode(dados.get("content", "")).decode("utf-8", errors="replace"))


def _casa_uma(caminho, entrada):
    if entrada.startswith(EM_QUALQUER_PASTA):
        return caminho.rsplit("/", 1)[-1] == entrada.removeprefix(EM_QUALQUER_PASTA)
    if entrada.endswith("/"):
        return caminho.startswith(entrada)
    return caminho == entrada


def casa(caminho, lista):
    if lista == TUDO:
        return True
    return any(_casa_uma(caminho.lower(), entrada.lower()) for entrada in lista)


def aviso(lista):
    return f" ({LISTA} da base não se lê; tudo conta como sensível)" if lista == TUDO else ""


def _git(pasta, *args):
    feito = subprocess.run(["git", "-C", pasta, *args], capture_output=True, check=False, timeout=60)
    if feito.returncode != 0:
        raise ListaNaoLida(f"não li {LISTA} na base")
    return feito.stdout.decode("utf-8", errors="replace")


def da_base_local(pasta):
    if not _git(pasta, "ls-tree", "HEAD", "--", LISTA):
        return ()
    return ler_lista(_git(pasta, "show", f"HEAD:{LISTA}"))
