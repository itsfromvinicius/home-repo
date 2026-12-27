import hashlib
import json
import os
import re
from datetime import datetime, timedelta, timezone

from scripts.coletor import guarda
from scripts.posts_x import marcar, revisar

PASTA = "robo-coleta"
DIA = timedelta(days=1)
FOLGA = timedelta(minutes=5)
LINK = re.compile(r"https://x\.com/[A-Za-z0-9_]{1,15}/status/([0-9]{1,19})")
BOTOES = ("reply", "quote")
ARQUIVO = re.compile(r"[0-9a-f]{12,64}\.(jpg|png|webp)")
TIPOS = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}
MAIOR_TEXTO = 280
MAIOR_NOTA = 500
DECISOES = "decisoes-versao.jsonl"
ESTADOS = ("devolvida", "recusada", "retomada")
VALE_REFAZER = timedelta(hours=3)
LIGADO = "refazer-ligado"
ANDAMENTO = "refazer-estado.json"
SEM_RASCUNHO = ("vazia", "invalida", "repetida", "erro", "expirado")
SEM_REFAZER = {
    "desligado": "não anotei: refazer ainda não está ligado",
    "prazo": "não anotei: refazer só vale para post de até 3 h",
}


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


def _decisoes(pasta):
    estados, abertos, notas = {}, set(), {}
    for linha in _linhas(pasta.parent / PASTA / DECISOES):
        if not isinstance(linha, dict):
            continue
        chave = tuple(str(linha.get(campo)) for campo in ("id", "tipo", "versao"))
        if linha.get("o_que") in ESTADOS:
            estados[chave] = linha
            abertos.add((*chave, str(linha.get("aberto"))))
        elif linha.get("o_que") == "nota":
            notas.setdefault(chave, {})[str(linha.get("rascunho"))] = str(linha.get("texto", ""))
    ligado = (pasta.parent / PASTA / LIGADO).exists()
    return estados, abertos, notas, _andamento(pasta), ligado


def _andamento(pasta):
    try:
        lido = json.loads((pasta.parent / PASTA / ANDAMENTO).read_text(encoding="utf-8"))["pedidos"]
        return {tuple(str(linha.get(c)) for c in ("id", "tipo", "versao", "quando")): _motivo(linha) for linha in lido}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def _motivo(linha):
    if linha.get("estado") == "gerando":
        return "gerando"
    return str(linha.get("motivo")) if linha.get("estado") in ("espera", "falhou", "venceu") else ""


def _visto(estado, aberto, original):
    if estado.get("o_que") in ("devolvida", "retomada") and aberto == estado.get("aberto"):
        return str(estado.get("rascunho") or original)
    return aberto or original


def _marca(texto):
    return hashlib.sha256(texto.encode()).hexdigest()[:12]


def _rascunhos(cru, numero, abertos, decisoes):
    estados, velhos, notas, andamento, _ = decisoes
    versoes = {tipo: _marca(str(cru[tipo])) for tipo in BOTOES if cru.get(tipo)}
    estado = {tipo: estados.get((numero, tipo, v), {}) for tipo, v in versoes.items()}
    versoes = {tipo: v for tipo, v in versoes.items() if estado[tipo].get("o_que") != "recusada"}
    refazendo = [tipo for tipo in versoes if estado[tipo].get("o_que") == "devolvida"]
    antigos = {(tipo, texto) for n, tipo, v, texto in velhos if n == numero and v != versoes.get(tipo)}
    abertos = {tipo: texto for tipo, texto in abertos.items() if (tipo, texto) not in antigos}
    return {
        "rascunhos": {tipo: _visto(estado[tipo], abertos.get(tipo), str(cru[tipo])) for tipo in versoes},
        "versoes": versoes,
        "refazendo": refazendo,
        "pedidos": {tipo: str(estado[tipo].get("texto") or "") for tipo in refazendo},
        "andamento": {
            tipo: andamento.get((numero, tipo, versoes[tipo], str(estado[tipo].get("quando"))), "")
            for tipo in refazendo
        },
        "notas": {
            tipo: [{"rascunho": r, "texto": t} for r, t in notas.get((numero, tipo, v), {}).items()]
            for tipo, v in versoes.items()
        },
        "abertos": [tipo for tipo in versoes if tipo in abertos],
    }


def tratados(pasta):
    decisoes = _decisoes(pasta)[0].items()
    recusadas = {chave[:2] for chave, linha in decisoes if linha["o_que"] == "recusada"}
    return {"fechados": set(_toques(pasta)[0]), "recusadas": recusadas}


def pendentes(pasta):
    agora, fechados = marcar.agora_no_fuso(pasta), _toques(pasta)[0]
    atuais = {}
    for dia in (agora - DIA, agora):
        for cru in _do_dia(pasta, dia) or []:
            if isinstance(cru, dict):
                atuais |= {(str(cru.get("id")), tipo): _marca(str(cru[tipo])) for tipo in BOTOES if cru.get(tipo)}
    return [
        {campo: linha.get(campo) for campo in ("id", "tipo", "versao", "texto", "rascunho", "quando")}
        for (numero, tipo, versao), linha in _decisoes(pasta)[0].items()
        if linha["o_que"] == "devolvida" and numero not in fechados and atuais.get((numero, tipo)) == versao
    ]


def _do_dia(pasta, dia):
    arquivo = pasta.parent / PASTA / "rascunhos" / f"{dia:%Y-%m-%d}.json"
    if not arquivo.exists():
        return []
    try:
        crus = json.loads(arquivo.read_text(encoding="utf-8"))["sininho"]
    except (ValueError, KeyError, TypeError):
        return None
    return crus if isinstance(crus, list) else None


def _publicado(cru, agora):
    try:
        momento = guarda.momento(cru["publicado_em"])
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    return momento if agora - DIA < momento <= agora + FOLGA else None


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


def _item(cru, agora, toques, decisoes):
    if not isinstance(cru, dict):
        return None
    link = LINK.fullmatch(str(cru.get("link")))
    momento = _publicado(cru, agora)
    if not link or link[1] != cru.get("id") or not momento:
        return None
    fechados, abertos = (lado.get(link[1], ()) for lado in toques)
    abertos = dict(abertos or {})
    lados = _rascunhos(cru, link[1], abertos, decisoes)
    if fechados or not lados["rascunhos"]:
        return None
    campos = _post(cru) | {"id": link[1], "link": link[0], "resposta_a": str(cru.get("resposta_a") or "")}
    campos |= {"citado": _post(cru.get("citado")), "acima": _post(cru.get("acima"))}
    campos["respondeu_a_voce"] = cru.get("respondeu_a_voce") is True
    campos |= {"sem_refazer": _sem_refazer(agora - momento, decisoes[-1])}
    return campos | lados | {"publicado_em": momento.astimezone(timezone.utc).isoformat()}


def _sem_refazer(idade, ligado):
    if not ligado:
        return "desligado"
    return "prazo" if idade > VALE_REFAZER else ""


def _aviso(pasta, itens):
    try:
        lido = json.loads((pasta.parent / PASTA / "aviso.json").read_text(encoding="utf-8"))
        quando, ids = str(lido["quando"]), {str(numero) for numero in lido["ids"]}
    except (OSError, ValueError, KeyError, TypeError):
        return None
    novos = len(ids & set(itens))
    return {"quando": quando, "novos": novos} if novos else None


def dados(pasta):
    agora = marcar.agora_no_fuso(pasta)
    toques, itens, falha = _toques(pasta), {}, False
    decisoes = _decisoes(pasta)
    for dia in (agora - DIA, agora):
        crus = _do_dia(pasta, dia)
        falha = falha or crus is None
        for item in filter(None, (_item(cru, agora, toques, decisoes) for cru in crus or [])):
            itens[item["id"]] = item
    novos = sorted(itens.values(), key=lambda item: (item["respondeu_a_voce"], item["publicado_em"]), reverse=True)
    return {"itens": novos, "falha": falha, "aviso": _aviso(pasta, itens)}


def resumo(pasta):
    lido = dados(pasta)
    prontos = [item for item in lido["itens"] if set(item["rascunhos"]) - set(item["refazendo"])]
    return {"responder": len(prontos), "aviso_responder": lido["aviso"]}


def _usei(item, pedido):
    tipo, texto = pedido.get("tipo"), pedido.get("texto")
    if (
        tipo not in set(item["rascunhos"]) - set(item["refazendo"])
        or not isinstance(texto, str)
        or not 0 < len(texto.strip()) <= MAIOR_TEXTO
    ):
        raise revisar.Recusa("não anotei: texto vazio, grande demais ou botão que já saiu")
    return {"tipo": tipo, "texto": texto}


def _inedito(pasta, agora):
    linhas = _linhas(pasta.parent / PASTA / DECISOES)
    usados = [datetime.fromisoformat(n["quando"]) for n in linhas if isinstance(n, dict) and n.get("quando")]
    depois = max(usados) + timedelta(microseconds=1) if usados else agora
    return max(agora, depois).isoformat(timespec="microseconds")


def _anotar(pasta, linha, nome="retorno.jsonl"):
    agora = datetime.now(timezone.utc)
    linha["quando"] = _inedito(pasta, agora) if nome == DECISOES else agora.isoformat(timespec="seconds")
    arquivo = guarda.pasta_privada(pasta.parent / PASTA) / nome
    with open(os.open(arquivo, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600), "a", encoding="utf-8") as aberto:
        aberto.write(json.dumps(linha, ensure_ascii=False) + "\n")
    return {}


def _pode_refazer(item, tipo):
    if item["sem_refazer"]:
        raise revisar.Recusa(SEM_REFAZER[item["sem_refazer"]])
    if tipo in item["refazendo"] and item["andamento"][tipo] not in SEM_RASCUNHO:
        raise revisar.Recusa("esse pedido de refazer já está guardado")


def _por_versao(pasta, item, pedido):
    tipo, o_que = pedido.get("tipo"), pedido["o_que"]
    if not item or tipo not in item["rascunhos"] or pedido.get("versao") != item["versoes"][tipo]:
        raise revisar.Recusa("não anotei: essa versão já saiu")
    if o_que == "retomada" and tipo not in item["refazendo"]:
        raise revisar.Recusa("não há pedido de refazer para voltar atrás")
    if o_que == "devolvida":
        _pode_refazer(item, tipo)
    nota, visto = str(pedido.get("texto") or "").strip(), pedido.get("rascunho")
    if len(nota) > MAIOR_NOTA or (o_que == "nota" and not nota):
        raise revisar.Recusa("não anotei: nota vazia ou grande demais")
    if not isinstance(visto, str) or len(visto) > MAIOR_TEXTO:
        raise revisar.Recusa("não anotei: rascunho grande demais")
    linha = {"id": item["id"], "tipo": tipo, "versao": item["versoes"][tipo], "o_que": o_que}
    linha |= {"texto": nota, "rascunho": visto}
    if tipo in item["abertos"]:
        linha["aberto"] = _toques(pasta)[1][item["id"]][tipo]
    return _anotar(pasta, linha, DECISOES)


def _desfazer(pasta, numero):
    fechado = _toques(pasta)[0].get(numero)
    if not fechado or "nao_serve" in fechado:
        raise revisar.Recusa("não há Postei para desfazer")
    return _anotar(pasta, {"id": numero, "o_que": "desfazer"})


def registrar(pasta, pedido):
    with guarda.tranca(guarda.pasta_privada(pasta.parent / PASTA) / "toques"):
        return _decidir(pasta, pedido)


def _decidir(pasta, pedido):
    if pedido.get("o_que") == "desfazer":
        return _desfazer(pasta, str(pedido.get("id")))
    item = next((item for item in dados(pasta)["itens"] if item["id"] == pedido.get("id")), None)
    o_que = pedido.get("o_que")
    if o_que == "nota" or o_que in ESTADOS:
        return _por_versao(pasta, item, pedido)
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
