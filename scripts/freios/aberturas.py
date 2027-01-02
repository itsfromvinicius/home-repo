import ctypes
import os
import struct
import subprocess
import sys

from scripts.freios import navegador

ABRIU = 0x20
ENTROU = 0x80
CRIOU = 0x100
APAGOU_A_PASTA = 0x400
MOVEU_A_PASTA = 0x800
SO_DIRETORIO = 0x01000000
SEM_SEGUIR_LINK = 0x02000000
PASTA = 0x40000000
EVENTO = struct.Struct("iIII")
ADOTAR_DESCENDENTES = 36


def exigir(resultado):
    if resultado == -1:
        erro = ctypes.get_errno()
        raise OSError(erro, os.strerror(erro))
    return resultado


def pastas(raiz):
    yield raiz
    with os.scandir(raiz) as itens:
        for item in itens:
            if item.is_dir(follow_symlinks=False):
                yield from pastas(raiz / item.name)


def arquivo(por_id, identificador, mascara, nome):
    if mascara == ABRIU | PASTA:
        return None
    if mascara in (CRIOU, ENTROU):
        return None
    if mascara != ABRIU:
        raise ValueError(f"captura incompleta: pasta alterada ou eventos perdidos ({mascara:#x})")
    return (por_id[identificador] / os.fsdecode(nome)).as_posix()


def ler(fd, por_id):
    vistos = set()
    while True:
        try:
            dados = os.read(fd, 65536)
        except BlockingIOError:
            return vistos
        if not dados:
            raise ValueError("captura incompleta: leitura interrompida")
        posicao = 0
        while posicao < len(dados):
            identificador, mascara, _, tamanho = EVENTO.unpack_from(dados, posicao)
            posicao += EVENTO.size
            nome = dados[posicao : posicao + tamanho].rstrip(b"\0")
            posicao += tamanho
            caminho = arquivo(por_id, identificador, mascara, nome)
            if caminho:
                vistos.add(caminho)


def executar(comando, raiz, libc):
    exigir(libc.prctl(ADOTAR_DESCENDENTES, 1, 0, 0, 0))
    ambiente = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    feito = subprocess.run(comando, cwd=raiz, env=ambiente, check=False)
    while True:
        try:
            os.waitpid(-1, 0)
        except ChildProcessError:
            return feito.returncode


def observar(comando, raiz):
    libc = ctypes.CDLL(None, use_errno=True)
    fd = exigir(libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC))
    try:
        por_id = {}
        eventos = ABRIU | ENTROU | CRIOU | APAGOU_A_PASTA | MOVEU_A_PASTA
        eventos |= SO_DIRETORIO | SEM_SEGUIR_LINK
        for pasta in pastas(raiz):
            identificador = exigir(libc.inotify_add_watch(fd, os.fsencode(pasta), eventos))
            por_id[identificador] = pasta.relative_to(raiz)
        codigo = executar(comando, raiz, libc)
        return codigo, ler(fd, por_id)
    finally:
        os.close(fd)


def conferir(comando, raiz, cobre=navegador.coberto, aviso=navegador.COMO_COBRIR):
    codigo, vistos = observar(comando, raiz)
    if not vistos:
        raise ValueError("a conferência não viu nenhum arquivo do repositório")
    fontes = {navegador.COMPILADO.sub(r"\1.py", nome) for nome in vistos}
    achados = sorted(nome for nome in fontes if not cobre(nome))
    for nome in achados:
        print(f"os testes abriram {nome}: {aviso}, em scripts/freios/navegador.py", file=sys.stderr)
    return codigo or int(bool(achados))


def main(argumentos):
    if argumentos[:1] == ["--robo"]:
        return conferir(argumentos[1:], navegador.RAIZ, navegador.do_robo, "ponha em DO_ROBO")
    return conferir(argumentos, navegador.RAIZ)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
