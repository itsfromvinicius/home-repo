import base64
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
from contextlib import suppress
from pathlib import Path

from scripts.agy_porteiro import porteiro

CHAVES = (".gemini/antigravity-cli/antigravity-oauth-token-unified", ".gemini/antigravity-cli/installation_id", ".gemini/antigravity-cli/jetski_state.pbtxt")
MARCAS_DE_SESSAO = (".gemini/antigravity-cli/antigravity-oauth-token-unified-session", ".gemini/antigravity-unified-session")
PEDACO = 12
TETO_DA_CHAVE = 1 << 16
TETO_DA_SAIDA = 8 << 20
COMECO_DE_CHAVE = re.compile(r"ya29\.|1//0|GOCSPX-|AIza[\w-]{20}|eWEyOS|MS8vM")
TRAVA = Path(__file__).with_name("agy_trava.py")


def comando_da_agy(binario, modelo, extras=()):
    return [str(binario), "--model", modelo, "--disable-slash-commands", "--input-format", "stream-json", "--output-format", "stream-json", *extras]


def _esperar_e_encerrar_o_grupo(processo, prazo):
    fim = time.monotonic() + prazo
    try:
        while not os.waitid(os.P_PID, processo.pid, os.WEXITED | os.WNOWAIT | os.WNOHANG):
            if time.monotonic() > fim:
                raise subprocess.TimeoutExpired("processo preso", prazo)
            time.sleep(0.05)
    finally:
        os.killpg(processo.pid, signal.SIGKILL)
        processo.wait()


def _texto(arquivo):
    arquivo.seek(0)
    dados = arquivo.read(TETO_DA_SAIDA + 1)
    if len(dados) > TETO_DA_SAIDA:
        raise OSError("a saída do processo preso passou do teto")
    return dados.decode("utf-8", "replace")


def preso(comando, casa, porta, ler=(), **opcoes):
    trabalho, temporarios = Path(casa, "trabalho"), Path(casa, "tmp")
    trabalho.mkdir(exist_ok=True)
    temporarios.mkdir(exist_ok=True)
    ambiente = {"HOME": str(casa), "TMPDIR": str(temporarios), "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "SSH_CONNECTION": "1"}
    ambiente |= dict.fromkeys(("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy"), f"http://127.0.0.1:{porta}")
    regras = {"escrever": [str(casa)], "ler": [comando[0], *map(str, ler)]}
    with porteiro(porta) as canal, tempfile.TemporaryFile() as entrada, tempfile.TemporaryFile() as saida, tempfile.TemporaryFile() as erros:
        trava = [sys.executable, "-I", "-B", str(TRAVA), json.dumps(regras | {"canal": canal.fileno()})]
        entrada.write(opcoes.get("input", "").encode())
        entrada.seek(0)
        processo = subprocess.Popen([*trava, *comando], cwd=trabalho, env=ambiente, stdin=entrada, stdout=saida, stderr=erros, start_new_session=True, pass_fds=(canal.fileno(),))
        canal.close()
        _esperar_e_encerrar_o_grupo(processo, opcoes["timeout"])
        return subprocess.CompletedProcess(comando, processo.returncode, _texto(saida), _texto(erros))


def casa_nova(pasta, conta):
    for relativo in CHAVES:
        origem = Path(conta, relativo)
        if origem.exists():
            destino = Path(pasta, relativo)
            destino.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            shutil.copyfile(origem, destino)
            destino.chmod(0o600)
    for relativo in MARCAS_DE_SESSAO:
        Path(pasta, relativo).touch(mode=0o600)
    return Path(pasta)


def segredos(casa):
    with suppress(OSError, ValueError, RecursionError, AttributeError, KeyError, TypeError):
        descritor = os.open(Path(casa, CHAVES[0]), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        with open(descritor, "rb") as arquivo:
            if stat.S_ISREG(os.fstat(descritor).st_mode):
                token = json.loads(arquivo.read(TETO_DA_CHAVE))["token"]
                return {valor for nome, valor in token.items() if nome.endswith("token") and isinstance(valor, str) and len(valor) >= PEDACO}
    return set()


def chaves_das_casas(conta, pasta):
    antes, depois = segredos(conta), segredos(pasta)
    return antes | depois if antes and depois else set()


def _so_letras(texto):
    return re.sub(r"[\W_]", "", texto).lower()


def _formas(segredo):
    cru = segredo.encode()
    yield segredo
    yield segredo[::-1]
    yield cru.hex()
    for sobra in range(3):
        yield base64.b64encode(cru[sobra:]).decode().rstrip("=")
        yield base64.urlsafe_b64encode(cru[sobra:]).decode().rstrip("=")


def _pedacos(texto):
    return {texto[n : n + PEDACO] for n in range(len(texto) - PEDACO + 1)}


def traz_chave(texto, chaves):
    aberto = re.sub(r"\\u([0-9a-fA-F]{4})", lambda achado: chr(int(achado[1], 16)), texto)
    if COMECO_DE_CHAVE.search(re.sub(r"\s", "", aberto)):
        return True
    visto = _pedacos(_so_letras(aberto))
    return any(visto & _pedacos(_so_letras(forma)) for chave in chaves for forma in _formas(chave))
