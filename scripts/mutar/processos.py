import ctypes
import os
import signal
import subprocess
import tempfile
import time
import uuid
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

PR_SET_CHILD_SUBREAPER = 36
PR_GET_CHILD_SUBREAPER = 37
PASSO_S = 0.2
CADA_S = 30


@dataclass(frozen=True)
class Feito:
    codigo: int | None
    gasto: float
    saida: str


def marcados(marca):
    alvo = f"{marca}=1".encode()
    for pasta in Path("/proc").glob("[0-9]*"):
        with suppress(OSError):
            if int(pasta.name) != os.getpid() and alvo in Path(pasta, "environ").read_bytes().split(b"\0"):
                yield int(pasta.name)


def matar(marca):
    for _ in range(50):
        vivos = list(marcados(marca))
        if not vivos:
            return
        for pid in vivos:
            with suppress(ProcessLookupError, PermissionError):
                os.kill(pid, signal.SIGKILL)
        time.sleep(PASSO_S / 2)


def _abrir(tarefa, ambiente, capturar):
    args, cwd = tarefa
    saida = tempfile.TemporaryFile() if capturar else None
    return subprocess.Popen(args, cwd=cwd, env=ambiente, stdout=saida, stderr=saida and subprocess.STDOUT), saida


def _esperar(abertos, fim, ao_andar):
    gastos = {}
    inicio = avisado = time.monotonic()
    while len(gastos) < len(abertos) and time.monotonic() < fim:
        time.sleep(PASSO_S)
        agora = time.monotonic()
        gastos |= {i: agora - inicio for i, (p, _) in enumerate(abertos) if i not in gastos and p.poll() is not None}
        if ao_andar and agora - avisado >= CADA_S:
            avisado = agora
            ao_andar()
    return gastos


def _ler(saida):
    if not saida:
        return ""
    with saida:
        saida.seek(0)
        return saida.read().decode("utf-8", errors="replace")


def _conferir_descendentes():
    with suppress(ChildProcessError):
        while True:
            pid, _ = os.waitpid(-1, os.WNOHANG)
            if not pid:
                raise OSError("descendente do motor ainda vivo")


def rodar_motores(tarefas, fim, ao_andar):
    prctl = ctypes.CDLL(None).prctl
    anterior = ctypes.c_int()
    if prctl(PR_GET_CHILD_SUBREAPER, ctypes.byref(anterior)) or prctl(PR_SET_CHILD_SUBREAPER, 1):
        raise OSError("não consegui acompanhar os descendentes do motor")
    try:
        feitos = rodar(tarefas, fim, ao_andar)
        _conferir_descendentes()
        return feitos
    finally:
        prctl(PR_SET_CHILD_SUBREAPER, anterior.value)


def rodar(tarefas, fim, ao_andar=None, capturar=True):
    marca = f"MUTAR_MARCA_{uuid.uuid4().hex}"
    ambiente = os.environ | {"PYTHONDONTWRITEBYTECODE": "1", marca: "1"}
    abertos = []
    inicio = time.monotonic()
    try:
        abertos.extend(_abrir(tarefa, ambiente, capturar) for tarefa in tarefas)
        gastos = _esperar(abertos, fim, ao_andar)
        codigos = [p.returncode if i in gastos else None for i, (p, _) in enumerate(abertos)]
    finally:
        matar(marca)
        for processo, _ in abertos:
            processo.kill()
            processo.wait()
    total = time.monotonic() - inicio
    return [Feito(codigos[i], gastos.get(i, total), _ler(saida)) for i, (_, saida) in enumerate(abertos)]
