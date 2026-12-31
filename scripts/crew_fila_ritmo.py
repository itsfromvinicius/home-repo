import os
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


class Ritmo:
    def __init__(self, coracao):
        self.coracao, self.processo, self.desde = coracao, None, 0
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
        self.processo, self.desde = self.abrir(), crew.time.time()

    def ocupado(self):
        if self.processo is None:
            return False
        codigo = self.processo.poll()
        if codigo is None:
            if crew.time.time() - self.desde > LIMITE_SEGUNDOS:
                self.derrubar()
            return True
        self.processo = None
        if codigo:
            dizer("a rodada da Fila falhou: %s" % crew.file_text(registro())[-500:])
        return False

    def derrubar(self):
        crew.module("crew_coracao").matar(self.processo.pid)
        self.desde = crew.time.time()
        texto = "a rodada da Fila passou de %d min presa e foi derrubada; a próxima tenta de novo"
        crew.emit("fila_falha", "fila", texto=texto % (LIMITE_SEGUNDOS // 60))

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
