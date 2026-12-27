import os
import subprocess
import sys
import threading
import time
from pathlib import Path

crew = None
INTERVALO = 300
ERRO = "leitura suspensa; conferir o recibo local"
falhou = threading.Event()
leitura = None
proxima = 0


def consultar(pasta, raiz):
    try:
        subprocess.run(
            [sys.executable, "-E", "-S", "-B", "-m", "scripts.fabrica.evento_ler", str(pasta)],
            cwd=raiz,
            env={},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=15,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        falhou.set()


def rodada():
    global leitura, proxima
    if os.environ.get("CREW_CHIEF_AQUI") != "1" or (leitura and leitura.is_alive()):
        return None
    if falhou.is_set():
        falhou.clear()
        return ERRO
    pasta = Path(crew.STATE, "_ler-476")
    try:
        if pasta.is_symlink() or not pasta.is_dir() or os.path.lexists(pasta / "fim.jsonl"):
            return None
        marco = pasta / "40863462985.json"
        if marco.is_symlink() or not marco.is_file() or time.monotonic() < proxima:
            return None
        proxima = time.monotonic() + INTERVALO
        leitura = threading.Thread(target=consultar, args=(pasta.resolve(), crew.ROOT), daemon=True)
        leitura.start()
    except (OSError, RuntimeError):
        return ERRO
    return None
