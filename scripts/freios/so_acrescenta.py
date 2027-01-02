import ast
import base64
import binascii
import re

from scripts.freios.github_api import ErroDoGitHub

LISTAS = {
    "scripts/freios/graves.py": "GRAVES",
    "scripts/fabrica/rigor.py": "TRAVAS",
    "scripts/freios/registro_da_pr.py": "CAMINHOS_SENSIVEIS",
}
ARQUIVO = re.compile(r"\.?[\w-]+(?:[./]\.?[\w-]+)*\.[a-z0-9]+")
TRECHO = re.compile(r"@@ -[0-9]+(?:,[0-9]+)? \+([0-9]+)(?:,([0-9]+))? @@")


def trechos_do_patch(patch):
    trechos = []
    for linha in patch.split("\n"):
        if achado := TRECHO.match(linha):
            trechos.append((int(achado[1]), achado[2] != "0", [], []))
            continue
        _, _, velhas, novas = trechos[-1]
        if linha[:1] in (" ", "-"):
            velhas.append(linha[1:])
        if linha[:1] in (" ", "+"):
            novas.append(linha[1:])
    return trechos


def antes_do_patch(depois, patch):
    linhas = depois.split("\n")
    for comeco, tem_novas, velhas, novas in reversed(trechos_do_patch(patch)):
        inicio = comeco - 1 if tem_novas else comeco
        if linhas[inicio : inicio + len(novas)] != novas:
            raise ValueError("o patch não bate com o arquivo")
        linhas[inicio : inicio + len(novas)] = velhas
    return "\n".join(linhas)


def lista_de(arvore, nome):
    achadas = [
        no.value
        for no in arvore.body
        if isinstance(no, ast.Assign) and [ast.unparse(alvo) for alvo in no.targets] == [nome]
    ]
    if len(achadas) != 1 or not isinstance(achadas[0], ast.Tuple):
        raise ValueError("a lista não está onde se espera")
    return achadas[0]


def arquivo_novo(item, antigos):
    if not isinstance(item, ast.Constant) or not isinstance(item.value, str):
        return False
    return bool(ARQUIVO.fullmatch(item.value)) and ast.dump(item) not in antigos


def so_cresceu(antes, depois, nome):
    velha, nova = (ast.parse(texto.encode("utf-8")) for texto in (antes, depois))
    antiga, crescida = lista_de(velha, nome), lista_de(nova, nome)
    antigos = [ast.dump(item) for item in antiga.elts]
    falta, somados = list(antigos), 0
    for item in crescida.elts:
        if falta and ast.dump(item) == falta[0]:
            falta.pop(0)
        elif arquivo_novo(item, antigos):
            somados += 1
        else:
            return False
    crescida.elts = antiga.elts
    return bool(somados) and not falta and ast.dump(velha) == ast.dump(nova)


def patch_inteiro(arquivo):
    return sum(linha[:1] in ("+", "-") for linha in arquivo["patch"].split("\n")) == arquivo["changes"]


def so_acrescentou(cliente, arquivo):
    nome = LISTAS.get(arquivo.get("filename"))
    if not nome or arquivo.get("status") != "modified" or arquivo.get("previous_filename"):
        return False
    try:
        if not patch_inteiro(arquivo):
            return False
        blob = cliente.pedir("GET", f"git/blobs/{arquivo['sha']}")
        depois = base64.b64decode(blob["content"]).decode("utf-8")
        return so_cresceu(antes_do_patch(depois, arquivo["patch"]), depois, nome)
    except (ErroDoGitHub, KeyError, TypeError, IndexError, SyntaxError, ValueError, binascii.Error):
        return False
