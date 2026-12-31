import json

from scripts.coletor import guarda, leitor_vps, prazo_x, sugestoes_x
from scripts.video.escrita import neon

ARQUIVO = "lote-do-neon.json"


class RevisaoAdiada(Exception):
    pass


ADIAM = (neon.SemCotaAgora, prazo_x.SemTempo, RevisaoAdiada)


def pendente(pasta, vistos, serve):
    lote = leitor_vps._ler_json(pasta / ARQUIVO)
    if not lote or any(p["numero"] in vistos for p in lote["posts"]):
        return None
    propostas = [i for i in lote["material"]["propostas"] if serve(lote["posts"][i["n"]])]
    return lote | {"material": lote["material"] | {"propostas": propostas}} if propostas else None


def _guardar(pasta, lote):
    guarda.trocar(pasta / ARQUIVO, json.dumps(lote, ensure_ascii=False))


def escrever(pasta, posts, dados, chamar):
    lote = {"posts": posts, "material": sugestoes_x.escrever(dados, chamar), "falhou": False}
    if lote["material"]["propostas"]:
        _guardar(pasta, lote)
    return lote


def revisar(pasta, lote, chamar):
    if not lote["material"]["propostas"]:
        return []
    try:
        return sugestoes_x.revisar(lote["material"], chamar)
    except ADIAM:
        raise
    except Exception as erro:
        if lote["falhou"]:
            raise
        _guardar(pasta, lote | {"falhou": True})
        raise RevisaoAdiada(f"revisor falhou ({type(erro).__name__}); resta uma tentativa") from erro


def concluir(pasta):
    (pasta / ARQUIVO).unlink(missing_ok=True)
