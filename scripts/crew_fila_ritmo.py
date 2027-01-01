import contextlib
import json
import os
import signal
import subprocess
import sys
import threading

Fail = None
crew = None

PASSO_SEGUNDOS = 20
LIMITE_SEGUNDOS = 600


def registro():
    return os.path.join(crew.STATE, "fila-ritmo.log")


def dizer(erro):
    crew.module("crew_vigia").avisar_erro("fila", erro)


def ocupada():
    return os.path.join(crew.STATE, "_fila-ocupada.json")


def trava_livre():
    with contextlib.suppress(FileNotFoundError, PermissionError):
        os.remove(ocupada())


def trava_ocupada():
    agora = crew.time.time()
    with crew.module("crew_fila").trancar(ocupada(), "fila", "o aviso da rodada presa está trancado"):
        visto = crew.file_state(ocupada())
        desde = visto.get("desde", agora)
        avisar = not visto.get("avisada") and agora - desde >= LIMITE_SEGUNDOS
        if avisar:
            texto = "a rodada da Fila está presa há %d min em outro processo e nada abre; encerre quem segura %s"
            trava = crew.posix(os.path.join(crew.STATE, "_fila-rodada.lock"))
            crew.emit("fila_falha", "fila", texto=texto % ((agora - desde) // 60, trava))
        crew.write_text(ocupada(), json.dumps(dict(desde=desde, avisada=avisar or visto.get("avisada", False))))


def estourar():
    try:
        texto = "a rodada da Fila passou de %d min presa e foi derrubada; a próxima tenta de novo"
        crew.emit("fila_falha", "fila", texto=texto % (LIMITE_SEGUNDOS // 60))
    finally:
        if os.name != "nt" and os.getpgrp() == os.getpid():
            os.killpg(os.getpid(), signal.SIGKILL)
        os._exit(1)


@contextlib.contextmanager
def prazo():
    relogio = threading.Timer(LIMITE_SEGUNDOS, estourar)
    relogio.daemon = True
    relogio.start()
    try:
        yield
    finally:
        relogio.cancel()


class Ritmo:
    def __init__(self, coracao):
        self.coracao, self.processo = coracao, None
        self.fim = threading.Event()
        self.fio = threading.Thread(target=self.andar, daemon=True)

    def __enter__(self):
        self.fio.start()
        return self

    def __exit__(self, *erro):
        self.fim.set()
        self.fio.join()

    def andar(self):
        while not self.fim.wait(PASSO_SEGUNDOS):
            try:
                self.passo()
            except Exception as e:
                dizer(getattr(e, "error", repr(e)))

    def passo(self):
        erro = crew.module("crew_recursos").refresh()
        if erro:
            dizer(erro)
        if self.ocupado() or not crew.module("crew_fila").pendentes():
            return
        self.processo = self.abrir()

    def ocupado(self):
        if self.processo is None:
            return False
        codigo = self.processo.poll()
        if codigo is None:
            return True
        self.processo = None
        if codigo:
            dizer("a rodada da Fila falhou: %s" % crew.file_text(registro())[-500:])
        return False

    def abrir(self):
        crew_py = os.path.join(os.path.dirname(os.path.abspath(__file__)), "crew.py")
        comando = [sys.executable, crew_py, "fila", "--andar", "--leve"]
        extra = dict(creationflags=0x08000000 | 0x00000200) if os.name == "nt" else dict(start_new_session=True)
        ambiente = crew.module("crew_coracao").ambiente(self.coracao.chief)
        with open(registro(), "w", encoding="utf-8") as log:
            return subprocess.Popen(
                comando,
                cwd=crew.ROOT,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                env=ambiente,
                **extra,
            )
