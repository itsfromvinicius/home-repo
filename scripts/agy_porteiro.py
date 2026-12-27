import errno
import fcntl
import os
import select
import socket
import struct
import threading
from contextlib import contextmanager
from pathlib import Path

CONECTAR, ESCUTAR = 42, 50
RECEBER, RESPONDER, ENTREGAR = 0xC0502100, 0xC0182101, 0x40182103
NO_LUGAR_DO_ANTIGO = 1
ESPERA_PELA_TRAVA_S = 30


def _soquete(chamada, porta):
    novo = socket.socket()
    try:
        novo.settimeout(10)
        if chamada == CONECTAR:
            novo.connect(("127.0.0.1", porta))
        elif chamada == ESCUTAR:
            novo.bind(("127.0.0.1", 0))
            novo.listen()
        else:
            raise PermissionError(errno.EPERM, "chamada inesperada")
    except OSError:
        novo.close()
        raise
    return novo


def _marcas(processo, descritor):
    for linha in Path("/proc", str(processo), "fdinfo", str(descritor)).read_text(encoding="utf-8").splitlines():
        if linha.startswith("flags:"):
            return int(linha.split()[1], 8)
    raise OSError(errno.EBADF, "descritor sem marcas")


def _atender(aviso, porta):
    pedido = bytearray(80)
    fcntl.ioctl(aviso, RECEBER, pedido)
    quem, processo, _, chamada = struct.unpack_from("=QIIi", pedido)
    descritor = struct.unpack_from("=I", pedido, 32)[0]
    erro = 0
    try:
        marcas = _marcas(processo, descritor)
        with _soquete(chamada, porta) as novo:
            novo.setblocking(not marcas & os.O_NONBLOCK)
            fcntl.ioctl(aviso, ENTREGAR, bytearray(struct.pack("=QIIII", quem, NO_LUGAR_DO_ANTIGO, novo.fileno(), descritor, marcas & os.O_CLOEXEC)))
    except OSError as falha:
        erro = -(falha.errno or errno.EPERM)
    fcntl.ioctl(aviso, RESPONDER, bytearray(struct.pack("=QqiI", quem, 0, erro, 0)))


def _atendeu(aviso, porta):
    try:
        _atender(aviso, porta)
    except OSError as falha:
        return falha.errno in (errno.ENOENT, errno.EINTR)
    return True


def _vigiar(aviso, porta, fim):
    espera = select.poll()
    espera.register(aviso, select.POLLIN)
    while not fim.is_set():
        prontos = espera.poll(200)
        if prontos and not (prontos[0][1] & select.POLLIN and _atendeu(aviso, porta)):
            return


def _receber_e_vigiar(canal, porta, fim):
    descritores = []
    try:
        canal.settimeout(ESPERA_PELA_TRAVA_S)
        descritores = socket.recv_fds(canal, 1, 1)[1]
        if descritores:
            _vigiar(descritores[0], porta, fim)
    except OSError:
        return
    finally:
        for descritor in descritores:
            os.close(descritor)


@contextmanager
def porteiro(porta):
    aqui, la = socket.socketpair()
    fim = threading.Event()
    vigia = threading.Thread(target=_receber_e_vigiar, args=(aqui, porta, fim), daemon=True)
    vigia.start()
    try:
        yield la
    finally:
        fim.set()
        la.close()
        vigia.join(ESPERA_PELA_TRAVA_S)
        aqui.close()
