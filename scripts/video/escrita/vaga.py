import ctypes
import fcntl
import json
import os
import signal
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from scripts.coletor import guarda

PAPEIS = ESCRITOR, REVISOR = ("escritor", "revisor")
VARIAVEL = "NEON_VAGAS"
CASA = Path.home() / ".local/state/home-repo/neon"
MORRE_COM_O_PAI = 1
NOTA, NORMAL, TESTE = 0, 1, 2
DO_CODIGO_ANTIGO = -1
PRIORIDADE = ContextVar("prioridade", default=NORMAL)


class PapelDesconhecido(ValueError):
    pass


def _senhas(pasta):
    return sorted(pasta.glob("*.senha"))


def _abrir(caminho):
    return os.open(caminho, os.O_RDWR | os.O_CREAT, 0o600)


def em_mudanca(pasta):
    lidos = json.loads((pasta / "posts/revisar/posts.json").read_text(encoding="utf-8"))["posts"]
    return {post["id"] for post in lidos if post["estado"] == "mudando"}


def prioridade_do(pasta, post):
    try:
        return NOTA if post in em_mudanca(pasta) else NORMAL
    except (OSError, ValueError, KeyError, TypeError):
        return NORMAL


def _tirar_senha(pasta, prioridade):
    with guarda.tranca(pasta):
        atuais = _senhas(pasta)
        minha = pasta / f"{int(atuais[-1].stem) + 1 if atuais else 1:09d}.senha"
        aberta = _abrir(minha)
        fcntl.flock(aberta, fcntl.LOCK_EX)
        os.write(aberta, str(prioridade).encode())
    return minha, aberta


def _ordem(senha):
    escrita = senha.read_text()
    return int(escrita) if escrita else DO_CODIGO_ANTIGO, senha.name


def _na_frente(pasta, minha):
    with guarda.tranca(pasta):
        eu = _ordem(minha)
        ordens = {}
        for senha in _senhas(pasta):
            try:
                ordens[senha] = _ordem(senha)
            except FileNotFoundError:
                continue
    return sorted((senha for senha, ordem in ordens.items() if ordem < eu), key=ordens.get)


def _apagar_se_ainda_for(senha, aberta):
    with guarda.tranca(senha.parent):
        if senha.exists() and senha.stat().st_ino == os.fstat(aberta).st_ino:
            senha.unlink()


def _esperar(senha):
    try:
        aberta = os.open(senha, os.O_RDWR)
    except FileNotFoundError:
        return
    try:
        fcntl.flock(aberta, fcntl.LOCK_SH)
        _apagar_se_ainda_for(senha, aberta)
    finally:
        os.close(aberta)


def _minha_vez(pasta, minha, atendimento, avisar):
    avisado = False
    while True:
        na_frente = _na_frente(pasta, minha)
        if na_frente and not avisado:
            avisar(len(na_frente))
            avisado = True
        for senha in na_frente:
            _esperar(senha)
        fcntl.flock(atendimento, fcntl.LOCK_EX)
        if not _na_frente(pasta, minha):
            return
        fcntl.flock(atendimento, fcntl.LOCK_UN)


@contextmanager
def vaga(papel, avisar=lambda na_frente: None, prioridade=None):
    if papel not in PAPEIS:
        raise PapelDesconhecido(f"papel {papel!r}: use {' ou '.join(PAPEIS)}")
    pasta = guarda.pasta_privada(Path(os.environ.get(VARIAVEL) or CASA) / papel)
    minha, aberta = _tirar_senha(pasta, PRIORIDADE.get() if prioridade is None else prioridade)
    atendimento = None
    try:
        atendimento = _abrir(pasta / "atendimento")
        _minha_vez(pasta, minha, atendimento, avisar)
        yield
    finally:
        minha.unlink(missing_ok=True)
        os.close(aberta)
        if atendimento is not None:
            os.close(atendimento)


def morrer_com_o_pai():
    ctypes.CDLL(None).prctl(MORRE_COM_O_PAI, signal.SIGKILL)
