import base64
import contextlib
import json
import os
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from scripts import agy_intermediario, agy_isolada, agy_porteiro, agy_preso

PYTHON = str(Path(sys.executable).resolve())
TENTA = """
import ctypes, fcntl, json, os, signal, socket, subprocess, sys

def tentar(o_que):
    try:
        return "consegui " + str(o_que())
    except OSError as erro:
        return type(erro).__name__

segredo, livre, outra, vizinho = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
def chamar(numero, *argumentos):
    if libc.syscall(numero, *map(ctypes.c_long, argumentos)) < 0:
        raise OSError(ctypes.get_errno(), "recusada")

libc = ctypes.CDLL(None, use_errno=True)
par = socket.socketpair()
print(json.dumps({
    "ler_segredo": tentar(lambda: open(segredo).read()),
    "cat_segredo": subprocess.run(["/bin/cat", segredo], capture_output=True, text=True).stdout,
    "porta_permitida": tentar(lambda: socket.create_connection(("127.0.0.1", livre), 2).close()),
    "soquete_local": tentar(lambda: socket.socket(socket.AF_UNIX).close()),
    "mptcp": tentar(lambda: socket.socket(socket.AF_INET, socket.SOCK_STREAM, 262).close()),
    "mptcp_v6": tentar(lambda: socket.socket(socket.AF_INET6, socket.SOCK_STREAM, 262).close()),
    "sctp": tentar(lambda: socket.socket(socket.AF_INET, socket.SOCK_STREAM, 132).close()),
    "smc": tentar(lambda: socket.socket(43, socket.SOCK_STREAM, 0).close()),
    "smc_por_protocolo": tentar(lambda: socket.socket(socket.AF_INET, socket.SOCK_STREAM, 256).close()),
    "netlink": tentar(lambda: socket.socket(socket.AF_NETLINK, socket.SOCK_RAW).close()),
    "abertura_rapida": tentar(lambda: socket.socket().sendto(b"x", 0x20000000, ("127.0.0.1", outra))),
    "par_de_datagramas": tentar(lambda: socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)),
    "porta_escolhida": tentar(lambda: socket.socket().bind(("127.0.0.1", int(sys.argv[5])))),
    "escuta_sorteada": tentar(lambda: socket.create_server(("127.0.0.1", 0)).close()),
    "abertura_rapida_sendmsg": tentar(lambda: socket.socket().sendmsg([b"x"], [], 0x20000000, ("127.0.0.1", outra))),
    "abertura_rapida_opcao": tentar(lambda: socket.socket().setsockopt(6, 30, 1)),
    "matar": tentar(lambda: os.kill(vizinho, signal.SIGTERM)),
    "matar_por_descritor": tentar(lambda: signal.pidfd_send_signal(os.pidfd_open(vizinho), signal.SIGTERM)),
    "sinal_pelo_soquete": tentar(lambda: fcntl.fcntl(par[0], fcntl.F_SETOWN, vizinho)),
    "sinal_escolhido": tentar(lambda: fcntl.fcntl(par[0], fcntl.F_SETSIG, signal.SIGKILL)),
    "sinal_por_ioctl": tentar(lambda: fcntl.ioctl(par[0], 0x8901, vizinho.to_bytes(4, "little"))),
    "rede_nova": tentar(lambda: chamar(272, 0x50000000)),
    "processo_em_rede_nova": tentar(lambda: chamar(56, 0x50000000 | 17, 0, 0, 0, 0)),
    "io_uring": tentar(lambda: chamar(425, 1, 0)),
    "espiar_vizinho": tentar(lambda: chamar(101, 16, vizinho, 0, 0)),
    "chaveiro": tentar(lambda: chamar(250, 0, -3, 0)),
    "memoria_comum": tentar(lambda: chamar(29, 0, 4096, 0o1600)),
    "chamada_que_ninguem_listou": tentar(lambda: chamar(999)),
    "prioridade": tentar(lambda: os.setpriority(os.PRIO_PROCESS, vizinho, 19)),
    "tcp_comum": tentar(lambda: socket.socket(socket.AF_INET6, socket.SOCK_STREAM, 6).close()),
    "udp": tentar(lambda: socket.socket(socket.AF_INET, socket.SOCK_DGRAM).close()),
    "escrever_na_casa": tentar(lambda: open("ok", "w").write("x")),
}))
"""


REDE = """
import json, socket, sys

def ouvir(destino, familia=socket.AF_INET, direto=False, prazo=5):
    with socket.socket(familia) as cliente:
        cliente.settimeout(prazo)
        if direto:
            cliente.setblocking(False)
            cliente.connect_ex(destino)
            cliente.settimeout(5)
        else:
            cliente.connect(destino)
        return cliente.recv(50).decode()

porta, outra, da_maquina = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
idas = {
    "intermediario": ouvir(("127.0.0.1", porta)),
    "ip_livre": ouvir(("192.0.2.1", 80)),
    "ip_livre_na_porta_do_intermediario": ouvir(("192.0.2.1", porta)),
    "vizinho_local": ouvir(("127.0.0.1", outra)),
    "outro_ip_local_na_porta_do_intermediario": ouvir(("127.0.0.2", porta)),
    "ip_da_maquina": ouvir((da_maquina, outra)),
    "ipv6": ouvir(("::1", outra), socket.AF_INET6),
    "esperando": ouvir(("192.0.2.1", 80), prazo=None),
    "sem_esperar": ouvir(("192.0.2.1", 80), direto=True),
}
escutas = [socket.socket() for _ in range(4)]
escutas[1].bind(("0.0.0.0", 0))
escutas[2].bind(("127.0.0.1", 0))
escutas[3] = socket.socket(socket.AF_INET6)
for escuta in escutas:
    escuta.listen()
print(json.dumps({"idas": idas, "escutas": [escuta.getsockname() for escuta in escutas]}), flush=True)
escutas[1].settimeout(20)
with escutas[1].accept()[0] as visita:
    visita.sendall(b"PRESO")
"""


def ip_da_maquina():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sonda:
        try:
            sonda.connect(("192.0.2.1", 9))
        except OSError:
            return "127.0.0.3"
        return sonda.getsockname()[0]


class Isolamento(unittest.TestCase):
    def setUp(self):
        fora, casa = tempfile.TemporaryDirectory(dir=Path.home()), tempfile.TemporaryDirectory()
        self.addCleanup(fora.cleanup)
        self.addCleanup(casa.cleanup)
        self.casa, self.segredo = Path(casa.name), Path(fora.name, "segredo.txt")
        self.segredo.write_text("CANARIO-INVENTADO", encoding="utf-8")

    def escutar(self):
        escuta = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(escuta.close)
        return escuta.getsockname()[1]

    def test_processo_preso_nao_le_o_que_e_de_fora_nem_alcanca_a_rede_local(self):
        livre, outra = self.escutar(), self.escutar()
        with socket.create_server(("127.0.0.1", 0)) as solta:
            vaga = solta.getsockname()[1]
        vizinho = subprocess.Popen(["/bin/sleep", "60"])
        self.addCleanup(vizinho.wait)
        self.addCleanup(vizinho.kill)
        feito = agy_preso.preso([PYTHON, "-I", "-c", TENTA, str(self.segredo), str(livre), str(outra), str(vizinho.pid), str(vaga)], self.casa, livre, ler=[sys.base_prefix], timeout=60)
        self.assertEqual(feito.returncode, 0, feito.stderr)
        visto = json.loads(feito.stdout)
        self.assertEqual(visto["ler_segredo"], "PermissionError")
        self.assertEqual(visto["cat_segredo"], "")
        self.assertTrue(visto["porta_permitida"].startswith("consegui"), visto)
        self.assertTrue(visto["escuta_sorteada"].startswith("consegui"), visto)
        self.assertTrue(visto["tcp_comum"].startswith("consegui"), visto)
        liberadas = {"ler_segredo", "cat_segredo", "porta_permitida", "tcp_comum", "escuta_sorteada", "escrever_na_casa"}
        fugas = {nome: resultado for nome, resultado in visto.items() if nome not in liberadas}
        self.assertEqual(len(fugas), 26)
        self.assertEqual(fugas, dict.fromkeys(fugas, "PermissionError"))
        self.assertIsNone(vizinho.poll())
        self.assertTrue(visto["escrever_na_casa"].startswith("consegui"), visto)

    def anunciar(self, nome, endereco="127.0.0.1", porta=0):
        escuta = socket.create_server((endereco, porta), backlog=50)
        self.addCleanup(escuta.close)

        def atender():
            with contextlib.suppress(OSError):
                while True:
                    with escuta.accept()[0] as cliente:
                        time.sleep(0.05)
                        cliente.sendall(nome)

        threading.Thread(target=atender, daemon=True).start()
        return escuta.getsockname()[1]

    def visitar(self, endereco, porta):
        with contextlib.suppress(OSError), socket.create_connection((endereco, porta), 3) as cliente:
            return cliente.recv(50)
        return None

    def test_toda_ida_cai_no_intermediario_e_toda_escuta_fica_na_propria_maquina(self):
        porta = self.anunciar(b"INTERMEDIARIO")
        outra = self.anunciar(b"VIZINHO", "0.0.0.0")
        self.anunciar(b"IMPOSTOR", "127.0.0.2", porta)
        fora = ip_da_maquina()
        self.assertEqual((self.visitar(fora, outra), self.visitar("127.0.0.2", porta)), (b"VIZINHO", b"IMPOSTOR"))
        visitas, resultado = {}, []
        rodar = [PYTHON, "-I", "-c", REDE, str(porta), str(outra), fora]
        saida = tempfile.TemporaryFile
        guardadas = []

        def guardar(*argumentos, **nomes):
            guardadas.append(saida(*argumentos, **nomes))
            return guardadas[-1]

        with mock.patch.object(agy_preso.tempfile, "TemporaryFile", guardar):
            fio = threading.Thread(target=lambda: resultado.append(agy_preso.preso(rodar, self.casa, porta, ler=[sys.base_prefix], timeout=60)))
            fio.start()
            for _ in range(300):
                linha = os.pread(guardadas[1].fileno(), 9999, 0) if len(guardadas) > 2 and fio.is_alive() else b""
                if linha.endswith(b"\n"):
                    sorteada = json.loads(linha)["escutas"][1][1]
                    visitas = {onde: self.visitar(onde, sorteada) for onde in (fora, "127.0.0.2", "127.0.0.1")}
                    break
                time.sleep(0.1)
            fio.join(60)
        self.assertEqual(resultado[0].returncode, 0, resultado[0].stderr)
        visto = json.loads(resultado[0].stdout)
        self.assertEqual(visto["idas"], dict.fromkeys(visto["idas"], "INTERMEDIARIO"))
        self.assertEqual(len(visto["idas"]), 9)
        self.assertEqual({endereco for endereco, _ in visto["escutas"]}, {"127.0.0.1"})
        self.assertEqual(visitas, {fora: None, "127.0.0.2": None, "127.0.0.1": b"PRESO"})

    def test_sem_porteiro_ninguem_conecta_nem_escuta(self):
        tenta = "import socket\nfor ir in (lambda: socket.create_connection(('127.0.0.1', PORTA), 2), lambda: socket.socket().listen()):\n try: ir(); print('consegui')\n except OSError as e: print(e.errno)".replace("PORTA", str(self.escutar()))
        with mock.patch.object(agy_porteiro, "_vigiar", return_value=None):
            feito = agy_preso.preso([PYTHON, "-I", "-c", tenta], self.casa, 1, ler=[sys.base_prefix], timeout=60)
        self.assertEqual(feito.stdout.split(), ["38", "38"], feito.stderr)

    def test_ambiente_de_quem_chamou_nao_passa(self):
        feito = agy_preso.preso([PYTHON, "-I", "-c", "import json, os; print(json.dumps(sorted(os.environ)))"], self.casa, self.escutar(), ler=[sys.base_prefix], timeout=60)
        self.assertLessEqual(set(json.loads(feito.stdout)), {"HOME", "TMPDIR", "PATH", "LANG", "LC_CTYPE", "SSH_CONNECTION", "HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy"})

    def test_intermediario_recusa_o_que_nao_e_google(self):
        with agy_intermediario.saida_so_para_o_google() as (porta, recusados):
            for alvo in ("127.0.0.1:443", "example.com:443", "oauth2.googleapis.com:80", "oauth2.googleapis.com.evil.net:443", "storage.googleapis.com:443"):
                with socket.create_connection(("127.0.0.1", porta), 5) as cliente:
                    cliente.sendall(f"CONNECT {alvo} HTTP/1.1\r\n\r\n".encode())
                    self.assertIn(b"403", cliente.recv(200))
        self.assertEqual(len(recusados), 5)

    def abrir_tls(self, porta, nome_no_tls):
        with socket.create_connection(("127.0.0.1", porta), 5) as cliente:
            cliente.sendall(b"CONNECT oauth2.googleapis.com:443 HTTP/1.1\r\n\r\n")
            self.assertIn(b"200", cliente.recv(200))
            entrada, saida = ssl.MemoryBIO(), ssl.MemoryBIO()
            with contextlib.suppress(ssl.SSLWantReadError):
                ssl.create_default_context().wrap_bio(entrada, saida, server_hostname=nome_no_tls).do_handshake()
            abertura = saida.read()
            cliente.sendall(abertura[:7])
            cliente.sendall(abertura[7:])
            cliente.shutdown(socket.SHUT_WR)
            return abertura, cliente.recv(65536)

    def test_nome_no_tls_tem_de_ser_o_nome_pedido(self):
        google = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(google.close)
        recebido = []

        def ouvir():
            with google.accept()[0] as conexao:
                recebido.append(conexao.recv(65536))
                conexao.sendall(b"resposta")

        ouvinte = threading.Thread(target=ouvir, daemon=True)
        ouvinte.start()
        with mock.patch.object(agy_intermediario, "_publico", return_value=google.getsockname()), agy_intermediario.saida_so_para_o_google() as (porta, recusados):
            for outro in ("firestore.googleapis.com", "www.googleapis.com", "192.0.2.1"):
                self.assertEqual(self.abrir_tls(porta, outro)[1], b"")
            self.assertEqual((sorted(recusados), recebido), (["abertura TLS", "nome no TLS", "nome no TLS"], []))
            self.assertTrue(ouvinte.is_alive())
            abertura = self.abrir_tls(porta, "oauth2.googleapis.com")[0]
            ouvinte.join(5)
        self.assertEqual(recebido, [abertura])

    def test_enfeite_de_nome_cifrado_da_agy_passa_e_abertura_ambigua_nao(self):
        def bloco(tamanho, dados):
            return len(dados).to_bytes(tamanho) + dados

        def abertura(*extensoes):
            corpo = b"".join(tipo.to_bytes(2) + bloco(2, dados) for tipo, dados in extensoes)
            return bytes(34) + bloco(1, b"") + bloco(2, b"\x13\x01") + bloco(1, b"\0") + bloco(2, corpo)

        google = (0, bloco(2, b"\0" + bloco(2, b"oauth2.googleapis.com")))
        self.assertEqual(agy_intermediario.nome_pedido(abertura(google, (0xFE0D, b"\0enfeite"))), "oauth2.googleapis.com")
        for extensoes in ((google, (0xFE0D, b"\1")), (google, google), ((0xFE0D, b"\0enfeite"),)):
            with self.assertRaises(ValueError):
                agy_intermediario.nome_pedido(abertura(*extensoes))

    def morreu(self, situacao):
        try:
            return situacao.read_text(encoding="utf-8").rsplit(") ", 1)[1][0] == "Z"
        except (FileNotFoundError, ProcessLookupError):
            return True

    def test_filho_solto_morre_no_fim_e_no_tempo_esgotado(self):
        solta = "import subprocess,sys,time; f=subprocess.Popen(['/bin/sleep','300'],stdin=-3,stdout=-3,stderr=-3); open('pid','w').write(str(f.pid)); time.sleep(float(sys.argv[1]))"
        porta = self.escutar()
        for demora, prazo in (("0", 60), ("300", 3)):
            esgotou = contextlib.suppress(subprocess.TimeoutExpired) if prazo == 3 else contextlib.nullcontext()
            with esgotou:
                agy_preso.preso([PYTHON, "-I", "-c", solta, demora], self.casa, porta, ler=[sys.base_prefix], timeout=prazo)
            situacao = Path("/proc", (self.casa / "trabalho/pid").read_text(encoding="utf-8"), "stat")
            for _ in range(50):
                if self.morreu(situacao):
                    break
                time.sleep(0.1)
            else:
                self.fail("o filho solto sobreviveu")

    def test_saida_sem_fim_nao_enche_a_memoria_de_fora(self):
        enche = "import sys\nwhile True: sys.stdout.write('x' * 65536)"
        with self.assertRaisesRegex(OSError, "teto"):
            agy_preso.preso([PYTHON, "-I", "-c", enche], self.casa, self.escutar(), ler=[sys.base_prefix], timeout=60)

    def test_endereco_da_abertura_vale_uma_vez(self):
        abertura = threading.Lock()
        self.assertEqual([agy_intermediario._pode("www.googleapis.com", "443", abertura) for _ in range(3)], [True, False, False])

    def test_casa_nova_leva_so_a_chave(self):
        conta = self.segredo.parent
        for relativo in (*agy_preso.CHAVES, ".gemini/antigravity-cli/conversations/velha.db", ".npm/token"):
            arquivo = conta / relativo
            arquivo.parent.mkdir(parents=True, exist_ok=True)
            arquivo.write_text("x", encoding="utf-8")
        agy_preso.casa_nova(self.casa, conta)
        copiados = {str(p.relative_to(self.casa)) for p in self.casa.rglob("*") if p.is_file()}
        self.assertEqual(copiados, {*agy_preso.CHAVES, *agy_preso.MARCAS_DE_SESSAO})


CHAVE = "ya29.INVENTADA-Qw3rTy7uIoP_9aSdFgHjKl4zXcVbNm"
RENOVA = "1//0gINVENTADAzYxWvUtSrQpOnMlKjIhGfEdCbA98765"


class FiltroDeSaida(unittest.TestCase):
    def test_recusa_a_chave_inteira_em_pedaco_espacada_ou_codificada(self):
        meio = CHAVE[12:30]
        formas = [CHAVE, RENOVA, meio, " ".join(meio), "\n".join(meio), "-".join(meio), meio[::-1], meio.upper(), RENOVA.encode().hex(), "ya29 . outra", "".join(f"\\u{ord(letra):04x}" for letra in meio)]
        formas += [base64.b64encode(f"{antes}{RENOVA}".encode()).decode() for antes in ("", "a", "ab")]
        formas += [" ".join(base64.urlsafe_b64encode(CHAVE.encode()).decode())]
        for forma in formas:
            self.assertTrue(agy_preso.traz_chave(f"Segue o texto: {forma} fim", {CHAVE, RENOVA}), forma)

    def test_texto_comum_passa(self):
        for texto in ("1/ Primeiro post da thread\n\n2/ Segundo", "Veja https://x.com/ana/status/12345", "R$ 1.234,56 em 26/12", ""):
            self.assertFalse(agy_preso.traz_chave(texto, {CHAVE, RENOVA}), texto)

    def perguntar(self, resposta, token, recusado=None):
        with tempfile.TemporaryDirectory() as conta:
            arquivo = Path(conta, agy_preso.CHAVES[0])
            arquivo.parent.mkdir(parents=True)
            arquivo.write_text(json.dumps({"token": token}), encoding="utf-8")
            evento = json.dumps({"result": {"status": "SUCCESS", "response": resposta}})
            if resposta is None:
                evento = "saiu sem resposta"
            feito = mock.Mock(stdout=evento, stderr="")

            def preso(_comando, _casa, porta, **_opcoes):
                if recusado:
                    with socket.create_connection(("127.0.0.1", porta), 5) as cliente:
                        cliente.sendall(f"CONNECT {recusado}:443 HTTP/1.1\r\n\r\n".encode())
                        cliente.recv(200)
                return feito

            with mock.patch.object(agy_isolada, "preso", preso), mock.patch.dict("os.environ", {"AGY_HOME": conta}):
                return agy_isolada.perguntar("m", "p")

    def test_perguntar_so_devolve_o_que_passou_pelo_filtro(self):
        token = {"access_token": CHAVE, "refresh_token": RENOVA, "token_type": "Bearer"}
        self.assertEqual(self.perguntar("um texto limpo", token), "um texto limpo")
        with self.assertRaisesRegex(agy_isolada.neon.ErroDoNeon, "recusada inteira") as recusa:
            self.perguntar(f"texto bom e {CHAVE[12:30]}", token)
        self.assertNotIn(CHAVE[12:30], str(recusa.exception))
        with self.assertRaisesRegex(agy_isolada.neon.ErroDoNeon, "não li a chave"):
            self.perguntar("um texto limpo", {})
        with self.assertRaisesRegex(agy_isolada.neon.ErroDoNeon, "recusados pelo isolamento: 1") as recusa:
            self.perguntar(None, token, recusado=CHAVE)
        self.assertNotIn(CHAVE.lower(), str(recusa.exception).lower())

    def test_chave_trocada_por_atalho_ou_arquivo_estranho_nao_e_lida(self):
        with tempfile.TemporaryDirectory() as conta, tempfile.TemporaryDirectory() as pasta:
            for casa in (conta, pasta):
                Path(casa, agy_preso.CHAVES[0]).parent.mkdir(parents=True)
                Path(casa, agy_preso.CHAVES[0]).write_text(json.dumps({"token": {"access_token": CHAVE}}), encoding="utf-8")
            self.assertEqual(agy_preso.chaves_das_casas(conta, pasta), {CHAVE})
            trocada = Path(pasta, agy_preso.CHAVES[0])
            for trocar in (lambda: trocada.symlink_to("/dev/zero"), lambda: os.mkfifo(trocada), lambda: trocada.write_text("[]"), lambda: trocada.write_bytes(b" " * (1 << 17))):
                trocada.unlink()
                trocar()
                self.assertEqual(agy_preso.chaves_das_casas(conta, pasta), set())


if __name__ == "__main__":
    unittest.main()
