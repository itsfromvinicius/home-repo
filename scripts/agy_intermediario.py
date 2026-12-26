import os
import select
import socket
import threading
from contextlib import contextmanager, suppress
from ipaddress import ip_address

DESTINOS = {"oauth2.googleapis.com", "daily-cloudcode-pa.googleapis.com", "cloudcode-pa.googleapis.com", "aicode.googleapis.com"}
SO_NA_ABERTURA = "www.googleapis.com"
ESPERA_S = 600
TETO_DE_CONEXOES = 32
TETO_DA_ABERTURA_TLS = 1 << 16
NOME_DO_SERVIDOR, NOME_CIFRADO = 0, 0xFE0D
ENFEITE_OU_ABERTURA_DE_FORA = b"\0"


def _publico(nome):
    for *_, endereco in socket.getaddrinfo(nome, 443, type=socket.SOCK_STREAM):
        if ip_address(endereco[0]).is_global:
            return endereco
    raise OSError(f"{nome} não tem endereço público")


def _repassar(um, outro):
    pares = {um: outro, outro: um}
    while True:
        prontos = select.select(list(pares), [], [], ESPERA_S)[0]
        if not prontos:
            return
        for origem in prontos:
            dados = origem.recv(65536)
            if not dados:
                return
            pares[origem].sendall(dados)


def _pode(nome, porta, abertura):
    if porta != "443":
        return False
    return nome in DESTINOS or (nome == SO_NA_ABERTURA and abertura.acquire(blocking=False))


class _Leitor:
    def __init__(self, dados):
        self.dados = dados

    def tirar(self, quantos):
        if quantos > len(self.dados):
            raise ValueError("abertura TLS truncada")
        parte, self.dados = self.dados[:quantos], self.dados[quantos:]
        return parte

    def bloco(self, tamanho):
        return self.tirar(int.from_bytes(self.tirar(tamanho)))


def nome_pedido(mensagem):
    leitor = _Leitor(mensagem)
    leitor.tirar(2 + 32)
    leitor.bloco(1)
    leitor.bloco(2)
    leitor.bloco(1)
    extensoes, nomes = _Leitor(leitor.bloco(2)), []
    while extensoes.dados:
        tipo, corpo = int.from_bytes(extensoes.tirar(2)), extensoes.bloco(2)
        if tipo == NOME_CIFRADO and corpo[:1] != ENFEITE_OU_ABERTURA_DE_FORA:
            raise ValueError("nome cifrado")
        if tipo == NOME_DO_SERVIDOR:
            lista = _Leitor(_Leitor(corpo).bloco(2))
            while lista.dados:
                nomes.append((lista.tirar(1), lista.bloco(2)))
    if len(nomes) != 1 or nomes[0][0] != b"\0":
        raise ValueError("sem um nome só")
    return nomes[0][1].decode("ascii").lower()


def _abertura_tls(cliente):
    cru, mensagem = b"", b""

    def ler(quantos):
        dados = b""
        while len(dados) < quantos:
            pedaco = cliente.recv(quantos - len(dados))
            if not pedaco:
                raise ValueError("fechou antes da abertura TLS")
            dados += pedaco
        return dados

    while len(mensagem) < 4 or len(mensagem) < 4 + int.from_bytes(mensagem[1:4]):
        cabeca = ler(5)
        corpo = ler(int.from_bytes(cabeca[3:]))
        cru, mensagem = cru + cabeca + corpo, mensagem + corpo
        if cabeca[0] != 22 or not corpo or mensagem[0] != 1 or len(cru) > TETO_DA_ABERTURA_TLS:
            raise ValueError("não é abertura TLS")
    return cru, nome_pedido(mensagem[4 : 4 + int.from_bytes(mensagem[1:4])])


def atender(cliente, recusados, abertura):
    with cliente, suppress(OSError, ValueError):
        cliente.settimeout(30)
        pedido = b""
        while b"\r\n\r\n" not in pedido and len(pedido) < 8192:
            pedaco = cliente.recv(4096)
            if not pedaco:
                return
            pedido += pedaco
        partes = pedido.split(b"\r\n", 1)[0].decode("latin-1").split()
        nome, _, porta = (partes[1] if len(partes) > 1 else "").lower().rpartition(":")
        if partes[:1] != ["CONNECT"] or not _pode(nome, porta, abertura):
            recusados.append("destino")
            cliente.sendall(b"HTTP/1.1 403 Forbidden\r\n\r\n")
            return
        cliente.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
        try:
            cru, pedido_no_tls = _abertura_tls(cliente)
        except ValueError:
            recusados.append("abertura TLS")
            return
        if pedido_no_tls != nome:
            recusados.append("nome no TLS")
            return
        with socket.create_connection(_publico(nome)[:2], timeout=30) as destino:
            destino.sendall(cru)
            _repassar(cliente, destino)


def servir(escuta, recusados):
    abertura, vagas = threading.Lock(), threading.BoundedSemaphore(TETO_DE_CONEXOES)

    def ocupar_vaga(cliente):
        try:
            atender(cliente, recusados, abertura)
        finally:
            vagas.release()

    with suppress(OSError):
        while True:
            cliente = escuta.accept()[0]
            if not vagas.acquire(blocking=False):
                cliente.close()
                continue
            try:
                threading.Thread(target=ocupar_vaga, args=(cliente,), daemon=True).start()
            except RuntimeError:
                vagas.release()
                cliente.close()


@contextmanager
def saida_so_para_o_google():
    escuta, recusados = socket.create_server(("127.0.0.1", 0)), []
    threading.Thread(target=servir, args=(escuta, recusados), daemon=True).start()
    try:
        yield escuta.getsockname()[1], recusados
    finally:
        escuta.close()


def main():
    if os.environ.get("LISTEN_PID") != str(os.getpid()) or os.environ.get("LISTEN_FDS") != "1":
        raise SystemExit("o systemd não entregou o soquete")
    servir(socket.socket(fileno=3), [])


if __name__ == "__main__":
    main()
