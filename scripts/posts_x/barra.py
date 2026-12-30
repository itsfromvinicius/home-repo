import fcntl
import json
import time
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

_ATIVAS = ContextVar("notas_da_barra", default=None)


def configuracao(pasta):
    try:
        return json.loads((pasta / "barra.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def _validar(nota):
    if not isinstance(nota, dict) or not isinstance(nota.get("evento"), str) or not nota["evento"]:
        raise ValueError("evento da barra incompleto")
    if nota.get("tipo") not in ("nota", "apagar", "encerrar", "reabrir"):
        raise ValueError("ação da barra desconhecida")
    if nota["tipo"] == "nota":
        if not isinstance(nota.get("ponto"), dict) or not isinstance(nota.get("texto"), str):
            raise ValueError("anotação da barra sem alvo ou texto")


def _ler(arquivo):
    fim = time.monotonic() + 0.1
    while True:
        try:
            fcntl.flock(arquivo, fcntl.LOCK_SH | fcntl.LOCK_NB)
            break
        except BlockingIOError:
            if time.monotonic() >= fim:
                raise
            time.sleep(0.005)
    ultimas = {}
    for linha in arquivo:
        nota = json.loads(linha)
        _validar(nota)
        ultimas[nota["evento"]] = nota
    return [nota for nota in ultimas.values() if nota["tipo"] == "nota"]


@contextmanager
def conferir(pasta):
    atual = _ATIVAS.get()
    if atual and atual[0] == pasta:
        yield atual[1]
        return
    caminho = configuracao(pasta).get("notas")
    try:
        arquivo = Path(caminho).open(encoding="utf-8") if caminho else None
    except FileNotFoundError:
        arquivo = None
    try:
        notas = _ler(arquivo) if arquivo else []
        token = _ATIVAS.set((pasta, notas))
        try:
            yield notas
        finally:
            _ATIVAS.reset(token)
    finally:
        if arquivo:
            arquivo.close()
