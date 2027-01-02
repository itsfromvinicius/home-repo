import posixpath
import re
import subprocess
from pathlib import Path

from scripts.fabrica import rigor
from scripts.freios.listas_juntadas import CODIGO, DE_CODIGO, juntado

DE_DOCUMENTO = re.compile(r"(?P<recuo>[ \t]*)[-*] \S.*")
COMUNS = {"100644", "100755"}


def e_regra(nome):
    return rigor.instrucao(nome) or nome.startswith((".github/", ".claude/", "docs/", *rigor.CONFIG_DOS_AGENTES))


def item_de(nome):
    sufixo = posixpath.splitext(nome)[1]
    if e_regra(nome):
        return None
    return DE_DOCUMENTO if sufixo == ".md" else DE_CODIGO if sufixo in CODIGO else None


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
    modo, item = lados["2"][0], item_de(nome)
    if modo not in COMUNS or not item:
        return None
    texto = juntado(nome, [git_cru("cat-file", "blob", lados[lado][1]) for lado in ("2", "1", "3")], item)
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
