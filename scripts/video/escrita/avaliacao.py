import hashlib
import json
from copy import deepcopy

ESCALA = ("contradiz a intenção", "problema grave", "fraco", "cumpre", "forte", "referência")
VERSAO = "escrita-1"


def _selo(dados):
    serial = json.dumps(dados, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(serial.encode()).hexdigest()


def _texto(valor):
    return isinstance(valor, str) and bool(valor.strip())


def _base(entrada):
    if not isinstance(entrada, dict) or not isinstance(entrada.get("pecas"), list):
        raise ValueError("esperava peças em lista")
    campos = [entrada.get(k) for k in ("versao", "formato", "contexto", "regras")]
    if not all(_texto(c) for c in campos):
        raise ValueError("faltam versão, formato, contexto ou regras")
    return [VERSAO, *campos]


def _pecas(entrada):
    pecas = {}
    for peca in entrada["pecas"]:
        if not isinstance(peca, dict) or not all(_texto(peca.get(k)) for k in ("id", "tipo")):
            raise ValueError("peça sem id ou tipo")
        if peca["id"] in pecas or not isinstance(peca.get("texto"), str):
            raise ValueError("peça repetida ou sem texto")
        pecas[peca["id"]] = {k: peca[k] for k in ("id", "tipo", "texto")}
    return list(pecas.values())


def chave(entrada):
    return _selo([_base(entrada), _pecas(entrada)])


def _chaves(entrada):
    base = _base(entrada)
    pecas = _pecas(entrada)
    return {
        p["id"]: _selo([base, pecas[i - 1] if i else None, p, pecas[i + 1] if i + 1 < len(pecas) else None])
        for i, p in enumerate(pecas)
    }


def chave_peca(entrada, identificador):
    return _chaves(entrada)[identificador]


def _validar(item, humano):
    origens = ("dono",) if humano else ("modelo", "regra")
    if not _texto(item.get("criterio")) or item.get("origem") not in origens:
        raise ValueError("critério ou origem inválidos")
    nota = item.get("nota")
    if nota is not None and (type(nota) is not int or nota not in range(len(ESCALA))):
        raise ValueError("pontuação inválida: use inteiros entre zero e cinco ou valor nulo")
    if (
        not humano
        and nota is not None
        and not all(_texto(item.get(k)) for k in ("trecho", "justificativa", "alternativa"))
    ):
        raise ValueError("nota sugerida sem evidência, justificativa ou alternativa")


def _anexar(pecas, item, campo, vencidas):
    if not isinstance(item, dict) or not _texto(item.get("peca")):
        raise ValueError("registro sem identificação da peça")
    peca = pecas.get(item["peca"])
    if not peca or peca["chave"] != item.get("chave"):
        vencidas.append(item)
        return
    _validar(item, campo == "notas")
    if not all(isinstance(item.get(k, ""), str) for k in ("trecho", "justificativa", "alternativa")):
        raise ValueError("evidência inválida")
    if item.get("trecho") and item["trecho"] not in peca["texto"]:
        raise ValueError("trecho fora da peça")
    item.setdefault("nota", None)
    peca[campo].append(item)


def anotar(entrada, identificador, criterio, nota):
    selo = chave_peca(entrada, identificador)
    nova = dict(peca=identificador, criterio=criterio, chave=selo, nota=nota, origem="dono")
    _validar(nova, True)
    copia = deepcopy(entrada)
    anteriores = copia.get("notas", [])
    copia["notas"] = [n for n in anteriores if (n.get("chave"), n.get("criterio")) != (selo, criterio)] + [nova]
    return copia


def do_codigo(entrada, tipo):
    from scripts.video.escrita import conferencia, leitura, tabela

    if tipo not in conferencia.TIPOS:
        raise ValueError("tipo de texto inválido")
    chaves = _chaves(entrada)
    textos = {p["id"]: p["texto"] for p in entrada["pecas"]}
    frases = [f._replace(onde=k) for k, texto in textos.items() for f in leitura.do_texto(texto, tipo=tipo)]
    resultado = conferencia.conferir(frases, regras=tabela.do_tipo(tipo))
    return [
        dict(
            peca=a.onde,
            chave=chaves[a.onde],
            criterio=a.regra,
            origem="regra",
            trecho=a.frase,
            justificativa=a.porque,
            alternativa=a.melhor,
            nota=2 if a.melhor.strip() and a.porque.strip() else None,
        )
        for a in resultado.avisos
        if _texto(a.frase) and a.frase in textos.get(a.onde, "")
    ]


def _do_motivo(pecas, chaves, motivo):
    trecho = motivo.get("trecho")
    if not _texto(trecho):
        return None
    ids = [p["id"] for p in pecas if trecho in p["texto"] and motivo.get("peca", p["id"]) == p["id"]]
    if len(ids) != 1:
        return None
    porque, troca = motivo.get("porque", ""), motivo.get("troca", "")
    return dict(
        peca=ids[0],
        chave=chaves[ids[0]],
        criterio=motivo.get("criterio", "revisao"),
        origem="modelo",
        trecho=trecho,
        justificativa=porque,
        alternativa=troca,
        nota=motivo.get("nota"),
    )


def do_papel(entrada, resposta, chave_revisada):
    if chave(entrada) != chave_revisada:
        return []
    if not isinstance(resposta, dict) or resposta.get("decisao") not in ("passa", "refaz"):
        raise ValueError("decisão do papel inválida")
    motivos = resposta.get("motivos")
    if not isinstance(motivos, list) or not all(isinstance(m, dict) for m in motivos):
        raise ValueError("motivos do papel inválidos")
    chaves = _chaves(entrada)
    itens = [_do_motivo(entrada["pecas"], chaves, motivo) for motivo in motivos]
    return [item for item in itens if item is not None]


def _avaliacoes(entrada, cache):
    tipo, revisao = entrada.get("codigo"), entrada.get("papel")
    if tipo is None and revisao is None:
        return []
    selo = _selo([chave(entrada), tipo, revisao])
    if cache is not None and selo in cache:
        return deepcopy(cache[selo])
    itens = do_codigo(entrada, tipo) if tipo is not None else []
    if revisao is not None:
        if not isinstance(revisao, dict):
            raise ValueError("parecer inválido")
        itens.extend(do_papel(entrada, revisao, revisao.get("chave")))
    if cache is not None:
        cache[selo] = deepcopy(itens)
    return itens


def relatorio(entrada, cache=None):
    chaves = _chaves(entrada)
    pecas = {p["id"]: dict(p, chave=chaves[p["id"]], avaliacoes=[], notas=[]) for p in _pecas(entrada)}
    vencidas = []
    for item in _avaliacoes(entrada, cache):
        _anexar(pecas, item, "avaliacoes", vencidas)
    for campo in ("avaliacoes", "notas"):
        registros = entrada.get(campo, [])
        if not isinstance(registros, list):
            raise ValueError("histórico inválido")
        for item in registros:
            _anexar(pecas, deepcopy(item), campo, vencidas)
    revisao = entrada.get("papel")
    selo = chave(entrada)
    return {
        "versao": entrada["versao"],
        "formato": entrada["formato"],
        "chave": selo,
        "estado_papel": "ausente" if revisao is None else "atual" if revisao.get("chave") == selo else "vencido",
        "pecas": list(pecas.values()),
        "vencidas": vencidas,
    }
