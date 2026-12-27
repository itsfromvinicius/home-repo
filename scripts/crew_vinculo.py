import os
import re
import stat
import tempfile
import time
from datetime import datetime
from pathlib import Path

crew = None
LIMITE = 128 * 1024
FALHAS = (OSError, ValueError, TypeError, AttributeError, OverflowError)
ARQUIVO = re.compile(r"[\w.-]+(?:/[\w.-]+){0,8}\.(?:html|md|pdf|png|csv|mp4|diff|py|sh)")


def privada(pasta):
    info = pasta.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_mode & 0o077:
        raise PermissionError


def valido(info, inicio, fim):
    return stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size > 0 and inicio <= info.st_mtime < fim


def relatorio(pasta, inicio, fim):
    try:
        fd = os.open(pasta / "report.md", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "rb") as f:
        if not valido(os.fstat(fd), inicio, fim):
            return None
        dados = f.read(LIMITE + 1)
    if len(dados) > LIMITE:
        raise ValueError
    return dados.decode("utf-8")


def referencias(texto, pasta):
    prefixos = (pasta.as_posix() + "/", "state/crew/" + pasta.name + "/")
    for termo in texto.split():
        alvo = termo.strip("`*(),;:[]<>\"'").removesuffix(".")
        for prefixo in prefixos:
            if alvo.startswith(prefixo):
                alvo = alvo[len(prefixo) :]
                break
        if (
            ARQUIVO.fullmatch(alvo)
            and alvo not in ("report.md", "brief.md")
            and not {".", ".."}.intersection(alvo.split("/"))
        ):
            yield alvo


def arquivo_da_vez(pasta, nome, inicio, fim):
    caminho = pasta
    for parte in nome.split("/"):
        caminho = caminho / parte
        if caminho.is_symlink():
            return False
    try:
        return valido(caminho.lstat(), inicio, fim)
    except (FileNotFoundError, NotADirectoryError):
        return False


def observar(meta, chave, tentativa, janela):
    inicio, fim = janela
    h = crew.module("historico_recursos")
    pasta = Path(crew.STATE) / meta["name"]
    if pasta.is_symlink() or pasta.parent != Path(crew.STATE) or pasta.name != meta["name"] or meta.get("host"):
        return "inconclusivo", None
    breve = pasta / "brief.md"
    if breve.exists():
        inicio = max(inicio, breve.lstat().st_mtime)
    texto = relatorio(pasta, inicio, fim)
    if texto is None:
        return "ausente", None
    nomes = set(referencias(texto, pasta))
    if len(nomes) > 64:
        raise ValueError
    ids = {h.opaco(chave, "artefato", tentativa, n) for n in nomes if arquivo_da_vez(pasta, n, inicio, fim)}
    return ("parcial", sorted(ids)) if ids else ("ausente", None)


def capturar(meta, notas):
    base = Path(crew.STATE) / "_observabilidade"
    try:
        if not (base / "vinculos.ativo").is_file():
            return None
        privada(base)
        h = crew.module("historico_recursos")
        with h.privado(base / "vinculos.ativo"), h.privado(base / "chave") as f:
            chave = f.read(33)
        if len(chave) != 32:
            raise ValueError
        inicio = datetime.fromisoformat(meta["started"])
        fim = datetime.fromisoformat(meta["closed"])
        tentativa = h.opaco(chave, "tentativa", meta["name"], h.utc(inicio))
        registro = dict(schema=1, tentativa=tentativa, utc=h.utc(fim), estado="erro", artefatos=None)
        if fim >= inicio:
            janela = inicio.timestamp(), min(time.time(), fim.timestamp() + 1)
            try:
                registro["estado"], registro["artefatos"] = observar(meta, chave, tentativa, janela)
            except FALHAS:
                notas.append("vínculo de artefato ilegível")
        return base / "vinculos", tentativa, h.texto(registro).encode()
    except FALHAS:
        notas.append("vínculo de artefato indisponível")
        return None


def salvar(registro, notas):
    if registro is None:
        return
    pasta, tentativa, dados = registro
    try:
        privada(pasta.parent)
        pasta.mkdir(mode=0o700, exist_ok=True)
        privada(pasta)
        with tempfile.NamedTemporaryFile(dir=pasta) as f:
            f.write(dados)
            f.flush()
            os.link(f.name, pasta / (tentativa + ".json"))
    except OSError:
        notas.append("vínculo de artefato não gravado")
