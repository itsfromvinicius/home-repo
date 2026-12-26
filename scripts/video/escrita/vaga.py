import ctypes
import fcntl
import os
import signal
from contextlib import contextmanager
from pathlib import Path

from scripts.coletor import guarda

PAPEIS = ESCRITOR, REVISOR = ("escritor", "revisor")
VARIAVEL = "NEON_VAGAS"
CASA = Path.home() / ".local/state/home-repo/neon"
MORRE_COM_O_PAI = 1


class PapelDesconhecido(ValueError):
    pass


def _senhas(pasta):
    return sorted(pasta.glob("*.senha"))


def _abrir(caminho):
    return os.open(caminho, os.O_RDWR | os.O_CREAT, 0o600)


def _tirar_senha(pasta):
    with guarda.tranca(pasta):
        atuais = _senhas(pasta)
        minha = pasta / f"{int(atuais[-1].stem) + 1 if atuais else 1:09d}.senha"
        aberta = _abrir(minha)
        fcntl.flock(aberta, fcntl.LOCK_EX)
    return minha, aberta


def _esperar(senha):
    try:
        aberta = os.open(senha, os.O_RDWR)
    except FileNotFoundError:
        return
    try:
        fcntl.flock(aberta, fcntl.LOCK_SH)
        senha.unlink(missing_ok=True)
    finally:
        os.close(aberta)


@contextmanager
def vaga(papel, avisar=lambda na_frente: None):
    if papel not in PAPEIS:
        raise PapelDesconhecido(f"papel {papel!r}: use {' ou '.join(PAPEIS)}")
    pasta = guarda.pasta_privada(Path(os.environ.get(VARIAVEL) or CASA) / papel)
    minha, aberta = _tirar_senha(pasta)
    try:
        na_frente = [senha for senha in _senhas(pasta) if senha < minha]
        if na_frente:
            avisar(len(na_frente))
        for senha in na_frente:
            _esperar(senha)
        yield
    finally:
        minha.unlink(missing_ok=True)
        os.close(aberta)


def morrer_com_o_pai():
    ctypes.CDLL(None).prctl(MORRE_COM_O_PAI, signal.SIGKILL)
