import signal
import time
from contextlib import contextmanager
from threading import Event

TOTAL_S = 17 * 60
MINIMO_S = 60


class SemTempo(Exception):
    pass


class Interrompida(Exception):
    pass


def contagem(relogio=time.monotonic):
    fim = relogio() + TOTAL_S
    return lambda: fim - relogio()


@contextmanager
def _despertar(segundos):
    def tocar(*_):
        raise SemTempo("o tempo da rotina acabou")

    anterior = signal.signal(signal.SIGALRM, tocar)
    signal.setitimer(signal.ITIMER_REAL, segundos)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, anterior)


def chamar(resta, funcao):
    segundos = resta()
    if segundos < MINIMO_S:
        raise SemTempo("não sobra tempo para outra chamada")
    comecou = Event()
    try:
        with _despertar(segundos):
            return funcao(comecou.set)
    except SemTempo as fim:
        if comecou.is_set():
            raise Interrompida("o tempo acabou no meio da chamada") from fim
        raise
