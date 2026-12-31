import json
import re
from datetime import datetime
from itertools import islice
from unicodedata import normalize

from scripts.coletor import guarda
from . import conta, fila, ideias, resultado, saiu, texto
from .caminho import link as link_do_post

ARQUIVO = f"{ideias.CAIXA}/hoje.json"
TAMANHO = 5
PALAVRAS = re.compile(r"[^\W\d_]+|\d+", re.UNICODE)


def _palavras(frase):
    limpa = texto.LINK.sub("", frase)
    return PALAVRAS.findall(normalize("NFC", limpa).casefold())


def _sinais(frase):
    return frozenset(p for p in _palavras(frase) if len(p) >= 4 or p.isdigit())


def _parecida(frase, sinais, posts):
    for chave, termos in posts:
        if frase and frase == chave:
            return True
        comuns = len(sinais & termos)
        if comuns >= 4 and 3 * comuns >= 2 * len(sinais | termos):
            return True
    return False


def _marcadas(caixa):
    return (v for v in caixa.values() if v.get("estado") == "publicada")


def _registros(pasta):
    return [r for r in saiu.ler(pasta) if r.get("rede") == fila.DO_X and r.get("conta") == conta.ARROBA]


def _postagens(pasta, caixa):
    registros = _registros(pasta)
    chaves = [r["chave"] for r in registros if r.get("chave")]
    chaves.extend(v["texto"] for v in _marcadas(caixa))
    sinais = [(" ".join(_palavras(chave)), _sinais(chave)) for chave in chaves]
    pecas = {r["peca"] for r in registros if r.get("peca")}
    return sinais, pecas


def _data_do_post(quando):
    try:
        return fila.momento(quando).timestamp()
    except (TypeError, ValueError):
        return float("-inf")


def _publicacoes(registros, marcadas):
    vistos = set()
    for r in sorted(registros, key=lambda linha: _data_do_post(linha.get("quando")), reverse=True):
        numero = str(r.get("id"))
        if not re.fullmatch(r"[0-9]+", numero) or numero in vistos:
            continue
        vistos.add(numero)
        yield {"texto": r.get("chave") or "Publicação", "link": link_do_post(numero), "numero": numero}
    for ideia in marcadas:
        yield {"texto": ideia["texto"], "link": ""}


def publicadas(pasta, pedido):
    inicio = ideias.inicio_da_pagina(pedido)
    caixa = ideias._ler(pasta)
    itens = list(_publicacoes(_registros(pasta), _marcadas(caixa)))
    pagina = itens[inicio : inicio + ideias.LOTE]
    resultados = resultado.montar(pasta, [i["numero"] for i in pagina if "numero" in i], caixa)
    for item in pagina:
        if numero := item.pop("numero", None):
            item["resultado"] = resultados[numero]
    return {"publicadas": pagina, "total": len(itens)}


def _pendente(ideia):
    return ideia.get("estado", "pendente") == "pendente"


def _candidatas(caixa, vistos, postagens):
    postadas, pecas = postagens
    aprovadas = {ideias.identidade(v["texto"]) for v in caixa.values() if v.get("estado") == "aprovada"}
    ordem = sorted(caixa, key=lambda i: (not caixa[i].get("vencida"), *ideias._ordem(caixa[i])), reverse=True)
    assuntos = set()
    for ident in ordem:
        item = caixa[ident]
        assunto = " ".join(item.get("assunto", "").casefold().split())
        repetido = assunto and assunto in assuntos
        if ident in vistos or not _pendente(item) or repetido or item.get("peca") in pecas:
            continue
        if ideias.identidade(item["texto"]) in aprovadas:
            continue
        trechos = [item["texto"], *item.get("rascunho", [])]
        if any(_parecida(" ".join(_palavras(t)), _sinais(t), postadas) for t in trechos):
            continue
        assuntos.add(assunto)
        yield ident


def _curto(frase):
    plana = " ".join(frase.split()) if isinstance(frase, str) else ""
    return plana if len(plana) <= 120 else plana[:119].rstrip() + "…"


def _contexto(ideia):
    if fato := _curto(ideia.get("fato")):
        return f"Fato: {fato}"
    for item in ideia.get("origens", []):
        fonte = _curto(item.get("fonte")) if isinstance(item, dict) else _curto(item)
        if fonte:
            return f"Origem: {fonte}"
    if rascunho := ideia.get("rascunho"):
        if trecho := _curto(rascunho[0]):
            return f"Rascunho: {trecho}"
    return ""


def _cartao(ident, ideia):
    return {
        "id": ident,
        "texto": ideia["texto"],
        "assunto": ideia.get("assunto", ""),
        "contexto": _contexto(ideia),
        "tem_rascunho": bool(ideia.get("rascunho")),
    }


def _ler(pasta, dia):
    try:
        sessao = json.loads((pasta / ARQUIVO).read_text(encoding="utf-8"))
        if sessao["dia"] == dia:
            return sessao
    except FileNotFoundError:
        pass
    return {"dia": dia, "rodada": 0, "ids": [], "vistos": []}


def _desfaziveis(sessao, caixa):
    voltas = []
    for ident in sessao["ids"]:
        if (ideia := caixa.get(ident)) and ideia.get("estado") in ("aprovada", "recusada") and ideia.get("tentativa"):
            voltas.append({"cartao": _cartao(ident, ideia), "tentativa": ideia["tentativa"]})
    return voltas


def _abrir_mais(sessao, pedido, pendem):
    return (
        pedido["acao"] == "mais"
        and pedido.get("dia") == sessao["dia"]
        and pedido.get("rodada") == sessao["rodada"]
        and not pendem
    )


def consultar(pasta, pedido):
    dia = datetime.now().astimezone(fila.fuso(pasta)).date().isoformat()
    with guarda.tranca(pasta / ideias.CAIXA):
        caixa = ideias._ler(pasta)
        sessao = _ler(pasta, dia)
        sinais = _postagens(pasta, caixa)
        pendem = [i for i in sessao["ids"] if i in caixa and _pendente(caixa[i])]
        iniciar = not sessao["rodada"] or _abrir_mais(sessao, pedido, pendem)
        vistos = sessao["vistos"] + sessao["ids"]
        if iniciar:
            pendem = list(islice(_candidatas(caixa, set(vistos), sinais), TAMANHO))
            sessao.update(rodada=sessao["rodada"] + 1, ids=pendem, vistos=vistos)
            guarda.trocar(pasta / ARQUIVO, json.dumps(sessao))
        restante = next(_candidatas(caixa, set(vistos + sessao["ids"]), sinais), None)
        return {
            "dia": dia,
            "rodada": sessao["rodada"],
            "total": len(sessao["ids"]),
            "pendentes": [_cartao(i, caixa[i]) for i in pendem],
            "voltas": _desfaziveis(sessao, caixa),
            "preparar": [i for i, v in caixa.items() if v.get("preparar") and not v.get("falha_preparo")],
            "falhas": [v["falha_preparo"] for v in caixa.values() if v.get("falha_preparo")],
            "mais": bool(restante),
        }
