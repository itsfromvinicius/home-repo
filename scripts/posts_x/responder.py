import json
import os
import re
from datetime import datetime, timedelta, timezone

from scripts.coletor import guarda
from scripts.posts_x import marcar, responder_contribuicao, revisar

PASTA = "robo-coleta"
RESPONDERAM = "responderam.json"
DIA = timedelta(days=1)
FOLGA = timedelta(minutes=5)
LINK = re.compile(r"https://x\.com/[A-Za-z0-9_]{1,15}/status/([0-9]{1,19})")
BOTOES = ("reply", "quote")
ARQUIVO = re.compile(r"[0-9a-f]{12,64}\.(jpg|png|webp)")
TIPOS = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}
MAIOR_TEXTO = 280


def _linhas(arquivo):
    if not arquivo.exists():
        return
    with open(arquivo, encoding="utf-8", errors="replace") as abertas:
        for linha in abertas:
            try:
                yield json.loads(linha)
            except ValueError:
                continue


def _toques(pasta):
    fechados, abertos = {}, {}
    for toque in _linhas(pasta.parent / PASTA / "retorno.jsonl"):
        if isinstance(toque, dict):
            numero, o_que, tipo = str(toque.get("id")), toque.get("o_que"), str(toque.get("tipo"))
            if o_que == "usei":
                abertos.setdefault(numero, {})[tipo] = str(toque.get("texto", ""))
            elif o_que == "desfazer":
                fechados.pop(numero, None)
            else:
                fechados.setdefault(numero, set()).add(tipo if o_que == "postei" else str(o_que))
    return fechados, abertos


def _do_dia(pasta, dia):
    arquivo = pasta.parent / PASTA / "rascunhos" / f"{dia:%Y-%m-%d}.json"
    if not arquivo.exists():
        return []
    try:
        crus = json.loads(arquivo.read_text(encoding="utf-8"))["sininho"]
    except (ValueError, KeyError, TypeError):
        return None
    return crus if isinstance(crus, list) else None


def _publicado(cru, agora, sem_prazo):
    try:
        momento = guarda.momento(cru["publicado_em"])
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    return momento if (sem_prazo or agora - DIA < momento) and momento <= agora + FOLGA else None


def _arquivo(nome):
    return nome if isinstance(nome, str) and ARQUIVO.fullmatch(nome) else ""


def _post(cru):
    if not isinstance(cru, dict):
        return None
    post = {chave: str(cru.get(chave) or "") for chave in ("nome", "autor", "texto")}
    imagens = cru.get("imagens")
    imagens = [nome for nome in map(_arquivo, imagens if isinstance(imagens, list) else []) if nome]
    return post | {"foto": _arquivo(cru.get("foto")), "imagens": imagens[:4], "video": _arquivo(cru.get("video"))}


def imagem(pasta, nome):
    arquivo = pasta.parent / PASTA / "img" / nome
    if not _arquivo(nome) or not arquivo.is_file():
        return None
    return TIPOS[arquivo.suffix[1:]], arquivo.read_bytes()


def _item(cru, agora, toques, responderam=False):
    if not isinstance(cru, dict):
        return None
    link = LINK.fullmatch(str(cru.get("link")))
    momento = _publicado(cru, agora, sem_prazo=responderam)
    if not link or link[1] != cru.get("id") or not momento:
        return None
    fechados, abertos = (lado.get(link[1], ()) for lado in toques)
    abertos = dict(abertos or {})
    acima = _post(cru.get("acima"))
    if responderam:
        if cru.get("respondido") is not False or not acima or not acima["autor"] or not acima["texto"].strip():
            return None
        rascunhos = {"reply": abertos.get("reply") or str(cru.get("reply") or "")}
    else:
        rascunhos = {tipo: abertos.get(tipo) or str(cru[tipo]) for tipo in BOTOES if cru.get(tipo)}
    if fechados or not rascunhos:
        return None
    campos = _post(cru) | {
        "id": link[1],
        "link": link[0],
        "resposta_a": str(cru.get("resposta_a") or ""),
    }
    campos |= {
        "citado": _post(cru.get("citado")),
        "acima": acima,
        "responderam": responderam,
    }
    if responderam:
        campos["mencao_no_fio"] = cru.get("mencao_no_fio") is True
    return (
        campos
        | {
            "publicado_em": momento.astimezone(timezone.utc).isoformat(),
            "rascunhos": rascunhos,
            "abertos": [tipo for tipo in rascunhos if tipo in abertos],
        }
        | ({"contribuicao": cru["contribuicao"]} if "contribuicao" in cru else {})
    )


def _aviso(pasta, itens):
    try:
        lido = json.loads((pasta.parent / PASTA / "aviso.json").read_text(encoding="utf-8"))
        quando, ids = str(lido["quando"]), {str(numero) for numero in lido["ids"]}
    except (OSError, ValueError, KeyError, TypeError):
        return None
    novos = len(ids & set(itens))
    return {"quando": quando, "novos": novos} if novos else None


def _responderam(pasta, agora, toques, itens):
    arquivo = pasta.parent / PASTA / RESPONDERAM
    try:
        crus = json.loads(arquivo.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return False
    except (OSError, ValueError):
        return True
    if not isinstance(crus, list):
        return True
    for cru in crus:
        if item := _item(cru, agora, toques, responderam=True):
            itens[item["id"]] = item
        elif isinstance(cru, dict) and cru.get("respondido") is True:
            itens.pop(str(cru.get("id")), None)
    return False


def dados(pasta):
    agora = marcar.agora_no_fuso(pasta)
    toques, itens, falha = _toques(pasta), {}, False
    for dia in (agora - DIA, agora):
        crus = _do_dia(pasta, dia)
        falha = falha or crus is None
        for item in filter(None, (_item(cru, agora, toques) for cru in crus or [])):
            itens[item["id"]] = item
    falha = _responderam(pasta, agora, toques, itens) or falha
    novos = sorted(
        itens.values(),
        key=lambda item: (item["responderam"], not item.get("mencao_no_fio"), item["publicado_em"]),
        reverse=True,
    )
    lista = responder_contribuicao.confirmar(pasta.parent / PASTA, novos, LINK)
    return {"itens": lista, "falha": falha, "aviso": _aviso(pasta, itens)}


def resumo(pasta):
    lido = dados(pasta)
    return {"responder": len(lido["itens"]), "aviso_responder": lido["aviso"]}


def _usei(item, pedido):
    tipo, texto = pedido.get("tipo"), pedido.get("texto")
    if tipo not in item["rascunhos"] or not isinstance(texto, str) or not 0 < len(texto.strip()) <= MAIOR_TEXTO:
        raise revisar.Recusa("não anotei: texto vazio, grande demais ou botão que já saiu")
    return {"tipo": tipo, "texto": texto}


def _anotar(pasta, linha):
    linha["quando"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    arquivo = guarda.pasta_privada(pasta.parent / PASTA) / "retorno.jsonl"
    with open(os.open(arquivo, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600), "a", encoding="utf-8") as aberto:
        aberto.write(json.dumps(linha, ensure_ascii=False) + "\n")
    return {}


def _desfazer(pasta, numero):
    fechado = _toques(pasta)[0].get(numero)
    if not fechado or "nao_serve" in fechado:
        raise revisar.Recusa("não há Postei para desfazer")
    return _anotar(pasta, {"id": numero, "o_que": "desfazer"})


def alvo(pedido):
    numero = pedido.get("id")
    return isinstance(numero, str) and re.fullmatch(r"[0-9]{1,19}", numero) and "pedido" not in pedido


def registrar(pasta, pedido):
    if not alvo(pedido):
        raise revisar.Recusa("Sem alvo.")
    with guarda.tranca(guarda.pasta_privada(pasta.parent / PASTA) / "toques"):
        return _decidir(pasta, pedido)


def _decidir(pasta, pedido):
    if pedido.get("o_que") == "desfazer":
        return _desfazer(pasta, str(pedido.get("id")))
    item = next((item for item in dados(pasta)["itens"] if item["id"] == pedido.get("id")), None)
    o_que = pedido.get("o_que")
    if not item or o_que not in ("usei", "postei", "nao_serve"):
        raise revisar.Recusa("este já saiu da lista")
    linha = {"id": item["id"], "autor": item["autor"], "o_que": o_que}
    if o_que == "usei":
        linha |= _usei(item, pedido)
    elif o_que == "postei":
        if pedido.get("tipo") not in item["abertos"]:
            raise revisar.Recusa("não anotei: esse botão ainda não foi aberto no X")
        linha["tipo"] = pedido["tipo"]
    return _anotar(pasta, linha)
