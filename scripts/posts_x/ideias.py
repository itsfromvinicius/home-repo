import hashlib
import json
from datetime import datetime
from uuid import UUID

from scripts.coletor import guarda

LOTE = 20
CAIXA = "caixa-de-ideias"
ARQUIVO = f"{CAIXA}/ideias.json"


def _ler(pasta):
    try:
        return json.loads((pasta / ARQUIVO).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def _gravar(pasta, caixa):
    guarda.trocar(pasta / ARQUIVO, json.dumps(caixa, ensure_ascii=False))


def identidade(texto):
    normal = " ".join(texto.casefold().split())
    return "ideia-" + hashlib.sha256(normal.encode()).hexdigest()


def anotar(pasta, texto):
    if not texto.strip():
        raise ValueError("a ideia está vazia")
    ident = identidade(texto)
    with guarda.tranca(pasta / CAIXA):
        caixa = _ler(pasta)
        atual = caixa.get(ident)
        if not atual or not atual["dono"]:
            ideia = {
                "texto": texto,
                "dono": True,
                "data": datetime.now().astimezone().isoformat(),
            }
            caixa[ident] = (atual or {}) | ideia
            _gravar(pasta, caixa)
    return ident


def _aberta(ideia):
    return ideia.get("estado") not in ("recusada", "publicada", "bloqueada")


def na_lista(pasta, ident):
    return _aberta(_ler(pasta)[ident])


def _ordem(ideia):
    return ideia["dono"], ideia.get("pontos", 0), ideia["data"]


def _linha(ident, ideia):
    titulo = " ".join(ideia.get("titulo", ideia["texto"]).split())
    return {
        "id": ident,
        "titulo": titulo[:135] + ("…" if len(titulo) > 135 else ""),
        "dono": ideia["dono"],
        "estado": ideia.get("estado", "pendente"),
        "vencida": ideia.get("vencida", False),
        "tem_rascunho": bool(ideia.get("rascunho")),
    }


def consultar(pasta, pedido):
    caixa = _ler(pasta)
    if pedido.get("acao") == "abrir":
        ideia = _achar(caixa, pedido)
        return {"texto": ideia["texto"], "rascunho": ideia.get("rascunho", [])}
    inicio = inicio_da_pagina(pedido)
    so_aprovadas = pedido.get("acao") == "aprovadas"
    visiveis = sorted(
        ((i, v) for i, v in caixa.items() if _visivel(v, so_aprovadas)),
        key=lambda par: _ordem(par[1]),
        reverse=True,
    )
    return {
        "ideias": [_linha(i, v) for i, v in visiveis[inicio : inicio + LOTE]],
        "total": len(visiveis),
        "anterior": max(0, inicio - LOTE) if inicio else None,
    }


def _visivel(ideia, so_aprovadas):
    return ideia.get("estado") == "aprovada" if so_aprovadas else _aberta(ideia)


def inicio_da_pagina(pedido):
    inicio = pedido.get("inicio", 0)
    if type(inicio) is not int or inicio < 0:
        raise ValueError("página inválida")
    return inicio


def _achar(caixa, pedido):
    ident = pedido.get("id")
    ideia = caixa.get(ident) if isinstance(ident, str) else None
    if not ideia or not _aberta(ideia):
        raise ValueError("ideia indisponível")
    return ideia


def _mudar(ideia, acao, tentativa):
    estado = ideia.get("estado", "pendente")
    if acao == "desfazer":
        if estado not in ("aprovada", "recusada") or ideia.get("tentativa") != tentativa:
            raise ValueError("a decisão mudou")
        ideia["estado"] = "pendente"
    else:
        if estado not in ("pendente", "aprovada") or (tentativa and estado != "pendente"):
            raise ValueError("ideia já decidida")
        ideia["estado"] = "aprovada" if acao == "aprovar" else "recusada"
    if tentativa and acao != "desfazer":
        ideia["tentativa"] = tentativa
    else:
        ideia.pop("tentativa", None)


def decidir(pasta, pedido):
    ident, acao, tentativa = pedido.get("id"), pedido.get("acao"), pedido.get("tentativa")
    if acao not in ("aprovar", "recusar", "desfazer") or not isinstance(ident, str):
        raise ValueError("decisão inválida")
    if tentativa is not None or acao == "desfazer":
        if not isinstance(tentativa, str) or str(UUID(tentativa)) != tentativa:
            raise ValueError("tentativa inválida")
    with guarda.tranca(pasta / CAIXA):
        caixa = _ler(pasta)
        ideia = caixa.get(ident)
        if not ideia:
            raise ValueError("ideia indisponível")
        _mudar(ideia, acao, tentativa)
        if acao == "aprovar":
            ideia["preparar"] = True
        _gravar(pasta, caixa)
    return {"estado": ideia["estado"]}


def anexar(pasta, ident, partes):
    if not isinstance(partes, list) or not partes or not all(isinstance(p, str) and p.strip() for p in partes):
        raise ValueError("o rascunho precisa de uma lista de partes em texto")
    with guarda.tranca(pasta / CAIXA):
        caixa = _ler(pasta)
        ideia = _achar(caixa, {"id": ident})
        ideia["rascunho"] = partes
        _gravar(pasta, caixa)
