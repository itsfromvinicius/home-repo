import hashlib
import json
import unicodedata
from typing import NamedTuple

from scripts.posts_x import revisar


class Parte(NamedTuple):
    texto: str
    imagens: tuple
    anexos: tuple


def _parte(pasta, parte):
    nomes = tuple(parte.get("imagens") or filter(None, [parte.get("imagem")]))
    anexos = tuple((pasta / "revisar" / "img" / nome).read_bytes() for nome in nomes)
    return Parte(unicodedata.normalize("NFC", parte["texto"]), nomes, anexos)


def ler(pasta, numero):
    versao = revisar._achar(revisar.ler(pasta), numero)["versoes"][-1]
    todas = (versao, versao.get("resposta"), *versao.get("mais", []))
    return [_parte(pasta, parte) for parte in todas if parte]


def selo(partes):
    aprovado = [{"texto": p.texto, "imagens": p.imagens, "sha": [hashlib.sha256(a).hexdigest()[:16] for a in p.anexos]} for p in partes]
    return hashlib.sha256(json.dumps(aprovado, sort_keys=True).encode()).hexdigest()[:16]
