import json
from datetime import datetime, timedelta

from scripts.coletor import guarda
from scripts.posts_x import fila, saiu
from scripts.posts_x.publicar import ESPACO

ARQUIVO = "batida.json"
RODADA_INTEIRA = timedelta(minutes=4, seconds=30)


def _ultima(pasta):
    try:
        quando = datetime.fromisoformat(json.loads((pasta / ARQUIVO).read_text(encoding="utf-8"))["quando"])
        return quando if quando.tzinfo is not None else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _fim_do_espaco(pasta, estado, rede, agora):
    saidas = [r for r in estado["registro"] if fila.rede_de(r) == rede and r["situacao"] != "nao_saiu"]
    if rede == fila.DO_X:
        saidas += saiu.recentes(pasta, agora)
    return [max(fila.momento(saida["quando"]) for saida in saidas) + ESPACO] if saidas else []


def _passou_a_valer(post, zona, fim_do_espaco):
    marcos = [fila.momento(post[campo], zona) for campo in ("quando", "aprovado_em") if post.get(campo)]
    return max(marcos + ([] if post.get("enviados") else fim_do_espaco))


def _chegou_a_hora(pasta, ultima, agora):
    try:
        zona = fila.fuso(pasta)
        estado = fila.ler(pasta)
        aprovados = [post for post in estado["posts"] if post["estado"] == "aprovado"]
        espacos = {rede: _fim_do_espaco(pasta, estado, rede, agora) for rede in set(map(fila.rede_de, aprovados))}
        return any(ultima < _passou_a_valer(post, zona, espacos[fila.rede_de(post)]) <= agora for post in aprovados)
    except (OSError, ValueError, KeyError, TypeError):
        return False


def e_hora(pasta, agora=None):
    agora = agora or datetime.now().astimezone()
    ultima = _ultima(pasta)
    recente = ultima is not None and timedelta(0) <= agora - ultima < RODADA_INTEIRA
    if recente and not _chegou_a_hora(pasta, ultima, agora):
        return False
    guarda.trocar(pasta / ARQUIVO, json.dumps({"quando": agora.isoformat()}))
    return True
