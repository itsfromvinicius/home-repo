import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from scripts.mutar import diff

MOLDE = "scripts/mutar/remoto.yml"
WORKFLOW = ".github/workflows/mutar-remoto.yml"
PRAZO_S = 2400
ESPERA_S = 10
VAZAMENTO = "scripts/aprender/vazamento.py"
MENSAGEM = "mutar: rodada descartavel"


class Falhou(RuntimeError):
    pass


def repositorio(raiz):
    url = diff.git(raiz, "remote", "get-url", "origin").strip()
    achado = re.search(r"github\.com[:/]([\w.-]+/[\w.-]+?)(?:\.git)?/?$", url)
    if not achado:
        raise Falhou("o origin não é um repositório do GitHub")
    return achado[1]


def _conferidores(copia, mensagem):
    yield ["sh", ".githooks/pre-commit"]
    yield ["sh", ".githooks/commit-msg", str(mensagem)]
    if not Path(copia, VAZAMENTO).is_file():
        raise Falhou(f"nada foi enviado: falta {VAZAMENTO}, sem ele a conferência das conversas não roda")
    yield [sys.executable, "-m", "scripts.aprender.vazamento", "--tudo-que-sobe", str(mensagem)]


def _conferir_o_envio(raiz, publicado, arvore, pasta):
    copia, mensagem = Path(pasta, "conferir"), Path(pasta, "mensagem")
    mensagem.write_text(f"{MENSAGEM}\n", encoding="utf-8")
    diff.git(raiz, "worktree", "add", "-q", "--detach", "--no-checkout", str(copia), publicado)
    try:
        diff.git(copia, "read-tree", "--reset", "-u", arvore)
        for comando in _conferidores(copia, mensagem):
            feito = subprocess.run(comando, cwd=copia, capture_output=True, text=True, errors="replace", check=False)
            if feito.returncode:
                motivo = f"{feito.stdout}{feito.stderr}"
                raise Falhou(f"nada foi enviado, o repositório é público e a conferência recusou:\n{motivo}")
    finally:
        diff.git(raiz, "worktree", "remove", "--force", str(copia))


def _arvore_de_agora(raiz, pasta):
    indice = Path(pasta, "indice")
    shutil.copyfile(Path(raiz, diff.git(raiz, "rev-parse", "--git-path", "index").strip()), indice)
    ambiente = os.environ | {"GIT_INDEX_FILE": str(indice)}
    diff.git(raiz, "add", "-u", env=ambiente)
    return diff.git(raiz, "write-tree", env=ambiente).strip(), ambiente


def _sem_rastreio(raiz):
    novos = diff.novos(raiz)
    codigo = [c for c in novos if Path(c).suffix in diff.PYTHON | diff.JS]
    if codigo:
        raise Falhou(f"arquivo de código novo não sobe sem você dizer; rode git add -N em: {', '.join(codigo)}")
    return novos


def _commit(raiz, arvore, pai):
    return diff.git(raiz, "commit-tree", arvore, "-p", pai, "-m", MENSAGEM).strip()


def _ja_publicado(raiz, commit, publicado):
    return diff.git(raiz, "merge-base", commit, publicado).strip() == commit


@dataclass(frozen=True)
class Ajustes:
    opcoes: str = ""
    maquinas: int = 1


def montar_commit(raiz, base, pasta, ajustes=Ajustes()):
    fora = _sem_rastreio(raiz)
    publicado = diff.base_comum(raiz, "origin/main")
    arvore, ambiente = _arvore_de_agora(raiz, pasta)
    pai = publicado
    if not _ja_publicado(raiz, base, publicado):
        antes = diff.git(raiz, "rev-parse", f"{base}^{{tree}}").strip()
        _conferir_o_envio(raiz, publicado, antes, pasta)
        base = pai = _commit(raiz, antes, publicado)
    _conferir_o_envio(raiz, publicado, arvore, pasta)
    molde = diff.git(raiz, "show", f"{arvore}:{MOLDE}").replace("__BASE__", base).replace("__OPCOES__", ajustes.opcoes)
    molde = molde.replace("__FATIAS__", str(list(range(ajustes.maquinas))))
    molde = molde.replace("__MAQUINAS__", str(ajustes.maquinas))
    blob = diff.git(raiz, "hash-object", "-w", "--stdin", entrada=molde).strip()
    diff.git(raiz, "update-index", "--add", "--cacheinfo", f"100644,{blob},{WORKFLOW}", env=ambiente)
    return _commit(raiz, diff.git(raiz, "write-tree", env=ambiente).strip(), pai), fora


def gh(*args):
    feito = subprocess.run(["gh", *args], capture_output=True, text=True, check=False)
    if feito.returncode:
        raise Falhou(f"gh {args[0]} {args[1]} falhou: {feito.stderr.strip()}")
    return feito.stdout


def esperar(repo, ramo, dormir=time.sleep, chamar=gh):
    fim = time.monotonic() + PRAZO_S
    while time.monotonic() < fim:
        rodadas = json.loads(chamar("run", "list", "-R", repo, "--branch", ramo, "--json", "databaseId,status,url"))
        if rodadas and rodadas[0]["status"] == "completed":
            return rodadas[0]
        dormir(ESPERA_S)
    raise Falhou(f"a rodada do ramo {ramo} não terminou em {PRAZO_S} s")


def _baixar(repo, rodada, pasta, chamar):
    try:
        chamar("run", "download", str(rodada["databaseId"]), "-R", repo, "-n", "mutar", "-D", pasta)
        return json.loads(Path(pasta, "mutar.json").read_text(encoding="utf-8"))
    except (Falhou, OSError, ValueError):
        raise Falhou(f"a rodada terminou sem relatório: {rodada['url']}") from None


def _cancelar(repo, ramo, chamar):
    for rodada in json.loads(chamar("run", "list", "-R", repo, "--branch", ramo, "--json", "databaseId,status")):
        if rodada["status"] != "completed":
            chamar("run", "cancel", str(rodada["databaseId"]), "-R", repo)


@dataclass(frozen=True)
class Ganchos:
    avisar: Callable
    dormir: Callable = time.sleep
    chamar: Callable = gh


def _acompanhar(repo, ramo, pasta, ganchos):
    dormir, chamar, avisar = ganchos.dormir, ganchos.chamar, ganchos.avisar
    terminou = False
    try:
        avisar(f"rodando no Actions, ramo {ramo}")
        rodada = esperar(repo, ramo, dormir, chamar)
        terminou = True
        avisar(f"rodada: {rodada['url']}")
        return _baixar(repo, rodada, pasta, chamar)
    finally:
        if not terminou:
            try:
                _cancelar(repo, ramo, chamar)
            except (Falhou, ValueError) as erro:
                avisar(f"não consegui cancelar a rodada do ramo {ramo}: {erro}")


def _apagar(raiz, ramo):
    if diff.git(raiz, "ls-remote", "origin", f"refs/heads/{ramo}"):
        diff.git(raiz, "push", "-q", "origin", "--delete", ramo)


def rodar(raiz, base, ganchos, ajustes=Ajustes()):
    repo = repositorio(raiz)
    with tempfile.TemporaryDirectory(prefix="mutar-envio-") as pasta:
        commit, fora = montar_commit(raiz, base, pasta, ajustes)
        if fora:
            ganchos.avisar(f"não enviei arquivo não rastreado (git add se o teste precisa): {', '.join(fora)}")
        ramo = f"medida/mutar-{commit[:12]}"
        try:
            diff.git(raiz, "push", "-q", "origin", f"{commit}:refs/heads/{ramo}")
            return _acompanhar(repo, ramo, pasta, ganchos)
        finally:
            _apagar(raiz, ramo)
