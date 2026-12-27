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
    global leitura
    if os.environ.get("CREW_CHIEF_AQUI") != "1" or (leitura and leitura.is_alive()):
        return None
    if falhou.is_set():
        falhou.clear()
        return ERRO
    pasta = Path(crew.STATE, "_ler-476")
    try:
        if not pasta.is_dir() or pasta.is_symlink() or not (pasta / "40863462985.json").is_file():
            return None
        ultima = pasta / "ultima"
        if ultima.exists() and time.time() - ultima.stat().st_mtime < INTERVALO:
            return None
        ultima.touch(mode=0o600)
        leitura = threading.Thread(target=consultar, args=(pasta.resolve(), crew.ROOT), daemon=True)
        leitura.start()
    except (OSError, RuntimeError):
        return ERRO
    return None
