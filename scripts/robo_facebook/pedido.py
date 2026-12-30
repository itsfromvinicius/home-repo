import hashlib
import json
import re
import unicodedata
from pathlib import Path
from typing import NamedTuple

SO_EU, AMIGOS, TODOS = "Somente eu", "Amigos", "Público"
PUBLICOS = (SO_EU, AMIGOS, TODOS)
IMAGENS = (".png", ".jpg", ".jpeg")
VIDEOS = (".mp4", ".mov")
MAXIMO_DE_IMAGENS = 5


class Recusado(RuntimeError):
    pass


class Pedido(NamedTuple):
    nome: str
    texto: str
    publico: str
    anexos: tuple

    @property
    def videos(self):
        return [a for a in self.anexos if a.suffix.lower() in VIDEOS]


def normal(texto):
    linhas = unicodedata.normalize("NFC", texto).replace("\xa0", " ").splitlines()
    return "\n".join(linha.rstrip() for linha in linhas).strip()


def _conferir_anexos(anexos):
    faltam = [a.name for a in anexos if not a.is_file()]
    if faltam:
        raise Recusado(f"anexo que não existe: {', '.join(faltam)}")
    if any(a.suffix.lower() not in IMAGENS + VIDEOS for a in anexos):
        raise Recusado("anexo de um tipo que o robô não conhece")
    videos = [a for a in anexos if a.suffix.lower() in VIDEOS]
    if len(videos) > 1 or (videos and len(anexos) > 1):
        raise Recusado("vídeo só sai sozinho, um por post")
    if len(anexos) > MAXIMO_DE_IMAGENS:
        raise Recusado(f"no máximo {MAXIMO_DE_IMAGENS} imagens por post")


def conferir_nome(nome):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", nome):
        raise Recusado("o nome do post só leva letras minúsculas, números e hífen")


def ler(casa, nome):
    conferir_nome(nome)
    arquivo = casa / "posts" / f"{nome}.json"
    if not arquivo.is_file():
        raise Recusado(f"não achei {arquivo}")
    dados = json.loads(arquivo.read_text(encoding="utf-8"))
    texto = normal(str(dados.get("texto", "")))
    if not texto:
        raise Recusado("o post precisa de texto: é por ele que o robô confere o que saiu")
    if dados.get("publico") not in PUBLICOS:
        raise Recusado(f"o público tem de ser um destes: {', '.join(PUBLICOS)}")
    anexos = tuple(arquivo.parent / Path(a) for a in dados.get("anexos", []))
    _conferir_anexos(anexos)
    return Pedido(nome, texto, dados["publico"], anexos)


def selo(pedido):
    marcas = [hashlib.sha256(a.read_bytes()).hexdigest() for a in pedido.anexos]
    aprovado = json.dumps([pedido.nome, pedido.texto, pedido.publico, marcas], ensure_ascii=False)
    return hashlib.sha256(aprovado.encode()).hexdigest()[:16]
