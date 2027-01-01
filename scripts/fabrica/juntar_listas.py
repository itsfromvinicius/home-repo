import json
import posixpath
import re
import subprocess
import tempfile
from pathlib import Path

from scripts.fabrica import rigor

MARCA = 31
TEXTO = r""""(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*'"""
ATOMO = rf"(?:{TEXTO}|[\w.\-]+)"
GRUPO = rf"{ATOMO}(?:\s*,\s*{ATOMO})*\s*,?"
VALOR = rf"(?:{ATOMO}|\(\s*{GRUPO}\s*\)|\[\s*{GRUPO}\s*\])"
DE_CODIGO = re.compile(rf"(?P<recuo>[ \t]*)(?:(?P<chave>{ATOMO})\s*:\s*)?{VALOR}\s*,")
DE_DOCUMENTO = re.compile(r"(?P<recuo>[ \t]*)[-*] \S.*")
ABRE_LISTA = re.compile(r"(?:[\[{]|=\s*\(|\bimport\s*\()")
CODIGO = {".py", ".js", ".mjs", ".ts", ".json"}
COMUNS = {"100644", "100755"}


def e_regra(nome):
    return rigor.instrucao(nome) or nome.startswith((".github/", ".claude/", "docs/", *rigor.CONFIG_DOS_AGENTES))


def item_de(nome):
    sufixo = posixpath.splitext(nome)[1]
    if e_regra(nome):
        return None
    return DE_DOCUMENTO if sufixo == ".md" else DE_CODIGO if sufixo in CODIGO else None


def partes(linhas):
    fora, atual, lado = [], None, 0
    marcas = ("<" * MARCA, "|" * MARCA, "=" * MARCA, ">" * MARCA)
    for linha in linhas:
        if atual is None and linha.startswith(marcas[0]):
            atual, lado = ([], [], []), 0
        elif atual is not None and linha.startswith(marcas[1]):
            lado = 1
        elif atual is not None and linha.rstrip("\n") == marcas[2]:
            lado = 2
        elif atual is not None and linha.startswith(marcas[3]):
            fora.append(atual)
            atual = None
        elif atual is not None:
            atual[lado].append(linha)
        else:
            fora.append(linha)
    return fora


def dentro_de_lista(antes, item, recuo):
    for linha in reversed(antes):
        lido = item.fullmatch(linha.rstrip("\n"))
        if not linha.strip() or (lido and lido["recuo"] == recuo):
            continue
        texto = linha.rstrip()
        abre = ABRE_LISTA.search(texto)
        return bool(abre) and abre.end() == len(texto) and len(texto) - len(texto.lstrip()) < len(recuo)
    return False


def sem_disputa(lidos):
    chaves = {}
    for lido in lidos:
        chave = lido.groupdict().get("chave")
        if chave and chaves.setdefault(chave.strip("\"'"), lido[0].strip()) != lido[0].strip():
            return False
    return True


def valor_solto_nos_dois(do_ramo, da_principal):
    comuns = {linha.rstrip("\n") for linha in do_ramo if linha in da_principal}
    return any(not DE_CODIGO.fullmatch(linha)["chave"] for linha in comuns)


def somar(antes, trecho, item):
    do_ramo, original, da_principal = trecho
    if original or not do_ramo or not da_principal:
        return None
    lidos = [item.fullmatch(linha.rstrip("\n")) for linha in (*da_principal, *do_ramo)]
    if not all(lidos) or len({lido["recuo"] for lido in lidos}) != 1 or not sem_disputa(lidos):
        return None
    if item is DE_CODIGO and (
        not dentro_de_lista(antes, item, lidos[0]["recuo"]) or valor_solto_nos_dois(do_ramo, da_principal)
    ):
        return None
    return da_principal + [linha for linha in do_ramo if linha not in da_principal]


def valido(nome, texto):
    try:
        if nome.endswith(".py"):
            compile(texto, nome, "exec")
        elif nome.endswith(".json"):
            json.loads(texto)
    except (SyntaxError, ValueError):
        return False
    return True


def tres_vias(lados):
    with tempfile.TemporaryDirectory() as pasta:
        arquivos = [Path(pasta) / str(lado) for lado in (2, 1, 3)]
        for arquivo, dados in zip(arquivos, lados):
            arquivo.write_bytes(dados)
        comando = ["git", "merge-file", "-p", "--diff3", f"--marker-size={MARCA}", *map(str, arquivos)]
        return subprocess.run(comando, capture_output=True, check=False).stdout


def juntado(nome, lados):
    item = item_de(nome)
    if not item or not all(dados.endswith(b"\n") and b"\0" not in dados for dados in lados):
        return None
    try:
        linhas = tres_vias(lados).decode("utf-8").split("\n")
    except UnicodeDecodeError:
        return None
    fora = []
    for parte in partes([f"{linha}\n" for linha in linhas[:-1]]):
        novas = [parte] if isinstance(parte, str) else somar(fora, parte, item)
        if novas is None:
            return None
        fora += novas
    texto = "".join(fora)
    return texto if valido(nome, texto) else None


def git_cru(*args):
    return subprocess.run(["git", "-c", "core.fsmonitor=false", *args], capture_output=True, check=True).stdout


def estagios():
    lidos = {}
    for item in git_cru("ls-files", "-u", "-z").decode("utf-8", "surrogateescape").split("\0"):
        if item:
            dados, caminho = item.split("\t", 1)
            modo, blob, lado = dados.split()
            lidos.setdefault(caminho, {})[lado] = (modo, blob)
    return lidos


def resolvido(nome, lados):
    if set(lados) != {"1", "2", "3"} or len({modo for modo, _ in lados.values()}) != 1:
        return None
    modo = lados["2"][0]
    if modo not in COMUNS:
        return None
    texto = juntado(nome, [git_cru("cat-file", "blob", lados[lado][1]) for lado in ("2", "1", "3")])
    return None if texto is None else (modo, texto)


def juntar(conflitos):
    lados = estagios()
    feitos = {nome: resolvido(nome, lados.get(nome, {})) for nome in conflitos}
    if not feitos or not all(feitos.values()):
        return False
    for nome, (modo, texto) in feitos.items():
        Path(nome).write_bytes(texto.encode("utf-8"))
        blob = git_cru("hash-object", "-w", "--no-filters", "--", nome).decode().strip()
        git_cru("update-index", "--add", "--cacheinfo", f"{modo},{blob},{nome}")
    return True
