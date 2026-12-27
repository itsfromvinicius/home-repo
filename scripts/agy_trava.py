import ctypes
import json
import os
import platform
import resource
import signal
import socket
import struct
import sys
from pathlib import Path

SISTEMA = ("/usr", "/lib", "/lib64", "/bin", "/etc/ssl", "/etc/ca-certificates", "/etc/ld.so.cache", "/etc/hosts", "/etc/nsswitch.conf", "/etc/resolv.conf", "/etc/localtime", "/proc/self", "/proc/sys", "/proc/meminfo", "/proc/cpuinfo", "/proc/stat")
EXECUTAR, ESCREVER, LER, LISTAR, TRUNCAR = 1, 2, 4, 8, 1 << 14
TUDO_EM_ARQUIVOS = (1 << 15) - 1
SO_DE_ARQUIVO = EXECUTAR | ESCREVER | LER | TRUNCAR
ABRIR_PORTA, CONECTAR = 1, 2
PORTA_SORTEADA = 0
MORRER_COM_O_PAI = 1
TETO_DE_ARQUIVO = 64 << 20
TUDO = 0xFFFFFFFF
SEM_AS_OPCOES = TUDO & ~(0x800 | 0x80000)
ABERTURA_RAPIDA = 0x20000000
ESPACOS_NOVOS = 0x7E020000
PERMITIDAS = {
    "arquivos": (0, 1, 2, 3, 4, 5, 6, 8, 17, 18, 19, 20, 21, 32, 33, 73, 74, 75, 76, 77, 78, 79, 80, 81, 82, 83, 84, 86, 87, 88, 89, 90, 91, 95, 137, 138, 217, 221, 257, 258, 262, 263, 264, 265, 266, 267, 268, 269, 280, 285, 292, 295, 296, 316, 326, 332, 436, 437, 439),
    "memória": (9, 10, 11, 12, 25, 26, 27, 28),
    "sinais do próprio processo": (13, 14, 15, 127, 128, 130, 131),
    "esperar": (7, 22, 23, 24, 35, 202, 213, 219, 230, 232, 233, 270, 271, 281, 290, 291, 293),
    "rodar e terminar": (58, 59, 60, 61, 158, 218, 231, 247, 273, 324, 334),
    "perguntas ao kernel": (39, 63, 96, 98, 99, 100, 102, 104, 107, 108, 110, 111, 115, 118, 120, 121, 124, 186, 204, 228, 229, 318),
    "soquete já aberto": (43, 45, 47, 48, 49, 51, 52, 55, 288),
}
CONNECT_E_LISTEN = (42, 50)
AVISAR_QUEM_ESTA_FORA = 0x7FC00000
COM_AVISO, ESPERA_FIRME = 8, 32
SOCKET, SOCKETPAIR, SENDTO, SENDMSG, SENDMMSG, TGKILL, PRLIMIT = 41, 53, 44, 46, 307, 234, 302
IOCTL, SETSOCKOPT, CLONE, FCNTL, PRCTL, CLONE3 = 16, 54, 56, 72, 157, 435
SO_COM = {
    SOCKET: ((0, TUDO, (2, 10)), (1, SEM_AS_OPCOES, (1,)), (2, TUDO, (0, 6))),
    SOCKETPAIR: ((0, TUDO, (1,)), (1, SEM_AS_OPCOES, (1,))),
    SENDTO: ((3, ABERTURA_RAPIDA, (0,)),),
    SENDMSG: ((2, ABERTURA_RAPIDA, (0,)),),
    SENDMMSG: ((3, ABERTURA_RAPIDA, (0,)),),
    SETSOCKOPT: ((1, TUDO, (1, 6, 41)), (2, TUDO, (1, 2, 4, 5, 6, 9, 26))),
    TGKILL: ((2, TUDO, (0, 23)),),
    PRLIMIT: ((0, TUDO, (0,)),),
    CLONE: ((0, ESPACOS_NOVOS, (0,)),),
    FCNTL: ((1, TUDO, (0, 1, 2, 3, 4, 5, 6, 7, 36, 37, 38, 1030, 1031, 1032)),),
    IOCTL: ((1, TUDO, (0x5401, 0x5413, 0x541B, 0x5421, 0x5450, 0x5451)),),
    PRCTL: ((0, TUDO, (3, 15, 16, 23, 0x53564D41)),),
}


class Bpf(ctypes.Structure):
    _fields_ = [("codigo", ctypes.c_uint16), ("sim", ctypes.c_uint8), ("nao", ctypes.c_uint8), ("k", ctypes.c_uint32)]


class Programa(ctypes.Structure):
    _fields_ = [("tamanho", ctypes.c_uint16), ("linhas", ctypes.POINTER(Bpf))]


def _conferir(retorno, o_que):
    if retorno < 0:
        raise OSError(ctypes.get_errno(), f"não consegui travar: {o_que}")
    return retorno


def _regra(libc, conjunto, caminho, direitos):
    try:
        descritor = os.open(caminho, os.O_PATH | os.O_CLOEXEC)
    except FileNotFoundError:
        return
    if not Path(caminho).is_dir():
        direitos &= SO_DE_ARQUIVO
    dados = ctypes.create_string_buffer(struct.pack("=Qi", direitos, descritor))
    _conferir(libc.syscall(445, conjunto, 1, dados, 0), caminho)
    os.close(descritor)


def _travar_arquivos_e_portas(libc, ler, escrever):
    if _conferir(libc.syscall(444, None, 0, 1), "Landlock") < 4:
        raise OSError("este kernel não limita a rede pelo Landlock")
    atributo = ctypes.create_string_buffer(struct.pack("=QQ", TUDO_EM_ARQUIVOS, ABRIR_PORTA | CONECTAR))
    conjunto = _conferir(libc.syscall(444, atributo, 16, 0), "conjunto de regras")
    for caminho in (*SISTEMA, *ler):
        _regra(libc, conjunto, caminho, EXECUTAR | LER | LISTAR)
    for caminho in (*escrever, "/dev/null"):
        _regra(libc, conjunto, caminho, TUDO_EM_ARQUIVOS)
    _regra(libc, conjunto, "/dev/urandom", LER)
    dados = ctypes.create_string_buffer(struct.pack("=QQ", ABRIR_PORTA, PORTA_SORTEADA))
    _conferir(libc.syscall(445, conjunto, 2, dados, 0), "porta")
    _conferir(libc.syscall(446, conjunto, 0), "aplicar")


def _filtro():
    carregar, igual, maior_ou_igual, e_bits, devolver = 0x20, 0x15, 0x35, 0x54, 0x06
    liberar, negar, matar = (devolver, 0, 0, 0x7FFF0000), (devolver, 0, 0, 0x00050000 | 1), (devolver, 0, 0, 0x80000000)
    nao_existe = (devolver, 0, 0, 0x00050000 | 38)
    linhas = [(carregar, 0, 0, 4), (igual, 1, 0, 0xC000003E), matar, (carregar, 0, 0, 0)]
    linhas += [(maior_ou_igual, 0, 1, 0x40000000), negar, (igual, 0, 1, CLONE3), nao_existe]
    for permitida in (numero for numeros in PERMITIDAS.values() for numero in numeros):
        linhas += [(igual, 0, 1, permitida), liberar]
    for chamada in CONNECT_E_LISTEN:
        linhas += [(igual, 0, 1, chamada), (devolver, 0, 0, AVISAR_QUEM_ESTA_FORA)]
    for chamada, condicoes in SO_COM.items():
        corpo = []
        for argumento, mascara, aceitos in condicoes:
            corpo += [(carregar, 0, 0, 16 + 8 * argumento), (e_bits, 0, 0, mascara)]
            corpo += [(igual, len(aceitos) - n, 0, valor) for n, valor in enumerate(aceitos)]
            corpo.append(negar)
        linhas += [(igual, 0, len(corpo) + 1, chamada), *corpo, liberar]
    linhas.append(negar)
    return (Bpf * len(linhas))(*(Bpf(*linha) for linha in linhas))


def trancar(ler, escrever, canal):
    if platform.machine() != "x86_64":
        raise OSError("isolamento só feito para x86_64")
    libc = ctypes.CDLL(None, use_errno=True)
    resource.setrlimit(resource.RLIMIT_FSIZE, (TETO_DE_ARQUIVO, TETO_DE_ARQUIVO))
    _conferir(libc.prctl(MORRER_COM_O_PAI, signal.SIGKILL, 0, 0, 0), "morrer com o pai")
    _conferir(libc.prctl(38, 1, 0, 0, 0), "no_new_privs")
    _travar_arquivos_e_portas(libc, ler, escrever)
    linhas = _filtro()
    aviso = _conferir(libc.syscall(317, 1, COM_AVISO | ESPERA_FIRME, ctypes.byref(Programa(len(linhas), linhas))), "seccomp")
    with socket.socket(fileno=canal) as fora:
        socket.send_fds(fora, [b"x"], [aviso])
    os.close(aviso)


def main(argumentos):
    regras = json.loads(argumentos[0])
    trancar(regras["ler"], regras["escrever"], regras["canal"])
    os.execv(argumentos[1], argumentos[1:])


if __name__ == "__main__":
    main(sys.argv[1:])
