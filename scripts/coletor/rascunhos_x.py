import argparse
import json
import statistics
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from scripts.coletor import candidatos_x, guarda, leitor_vps, lote_x, prazo_x, selecao_x, sugestoes_x

TETO_DO_DIA = 10
VALE = timedelta(hours=24)
AVISA_A_PARTIR_DAS = 8
VALIDADE_NA_ABA = timedelta(hours=24)
NAO_SERVE_QUE_TIRA = 3


def _do_dia(pasta, dia):
    return leitor_vps._ler_json(pasta / "rascunhos" / f"{dia}.json") or {"sininho": [], "tentados": []}


def _notas(pasta):
    notas = {}
    caminho = pasta / "retorno.jsonl"
    for linha in caminho.read_text(encoding="utf-8").splitlines() if caminho.exists() else []:
        try:
            toque = json.loads(linha)
            autor, valor = selecao_x.autor(toque), {"usei": 1, "nao_serve": -1}[toque["o_que"]]
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
        notas[autor] = notas.get(autor, 0) + valor
    return notas


def _novos(persona, agora, vistos, registros):
    dele = candidatos_x.interesses(persona, agora)
    notas = _notas(persona / "robo-coleta")
    novos = {}
    for r in registros:
        numero, autor = r["id"].rsplit(":", 1)[1], selecao_x.autor(r)
        if r.get("secao") != "marcados" or autor == leitor_vps.DELE or numero in vistos:
            continue
        if not _vale(r, agora) or notas.get(autor, 0) <= -NAO_SERVE_QUE_TIRA:
            continue
        cruza = sorted(candidatos_x.termos(r["texto"]) & dele)[:5]
        if cruza:
            novos[numero] = r | {"numero": numero, "cruza": cruza, "nota": notas.get(autor, 0)}
    return sorted(novos.values(), key=lambda r: (r["nota"], guarda.momento(r["data"])), reverse=True)


def _por_post(aprovadas):
    itens = {}
    for ficha in aprovadas:
        itens.setdefault(ficha["n"], {})[ficha["tipo"]] = ficha
    return sorted(itens.items())


def _contribuicao(ficha):
    return {k: ficha[k] for k in ("tipo", "motivo", "fonte")}


def _ideia(ficha, post, agora):
    return {
        "id": post["numero"],
        "fonte": "x-sininho",
        "link": post["link"],
        "data": agora.isoformat(),
        "texto": ficha["texto"],
        "modelo": sugestoes_x.MODELO,
        "contribuicao": _contribuicao(ficha),
    }


def _cartao(item, textos, post, agora):
    return {
        "id": post["numero"],
        "link": post["link"],
        "autor": post["autor"],
        "texto": post["texto"],
        "publicado_em": post["data"],
        "visto_em": post["visto_em"],
        "rascunhado_em": agora.isoformat(),
        "cruza": post["cruza"],
        **textos,
        "modelo": sugestoes_x.MODELO,
        "contribuicao": _contribuicao(item[next(t for t, corpo in textos.items() if corpo)]),
    }


def _juntar(feito, posts, aprovadas, agora):
    restam = _restam(feito)
    cartoes, ideias = [], []
    for n, item in _por_post(aprovadas):
        textos = {t: item[t]["texto"] if t in item and restam[t] > 0 else "" for t in restam}
        for tipo, corpo in textos.items():
            restam[tipo] -= bool(corpo)
        if ideia := item.get("ideia"):
            ideias.append(_ideia(ideia, posts[n], agora))
        if any(textos.values()):
            cartoes.append(_cartao(item, textos, posts[n], agora))
    return cartoes, ideias


def _restam(feito):
    return {tipo: TETO_DO_DIA - sum(bool(i[tipo]) for i in feito["sininho"]) for tipo in ("reply", "quote")}


def _vale(post, agora):
    return guarda.momento(post["data"]) + VALE >= agora


def rascunhar(persona, agora, perguntar=None, resta=None):
    pasta = guarda.pasta_privada(persona / "robo-coleta")
    chamar = perguntar or sugestoes_x.do_neon(resta or prazo_x.contagem())
    hoje = leitor_vps.dia_dele(persona, agora).date()
    dia = hoje.isoformat()
    feito = _do_dia(pasta, dia)
    vistos = {*feito["tentados"], *_do_dia(pasta, (hoje - timedelta(days=1)).isoformat())["tentados"]}

    def fechar(posts, aprovadas):
        cartoes, ideias = _juntar(feito, posts, aprovadas, agora)
        feito["tentados"] += [p["numero"] for p in posts]
        feito["sininho"] += cartoes
        destino = guarda.pasta_privada(pasta / "rascunhos") / f"{dia}.json"
        guarda.trocar(destino, json.dumps(feito, ensure_ascii=False, indent=1))
        guarda.acrescentar(pasta / "ideias-do-sininho.jsonl", ideias)
        lote_x.concluir(pasta)
        return len(cartoes)

    lote = lote_x.pendente(pasta, vistos, lambda p: _vale(p, agora))
    if lote:
        novos = lote["posts"]
    else:
        registros = guarda.ler(persona / "bruto/x-robo.jsonl")
        candidatos = _novos(persona, agora, vistos, registros)
        novos = selecao_x.intercalar(candidatos, feito["tentados"], registros, max(_restam(feito).values()))
        if not novos:
            return 0
        dados = sugestoes_x.material(pasta, novos)
        if perguntar is None and not dados["fontes_proprias"]:
            return 0
    try:
        lote = lote or lote_x.escrever(pasta, novos, dados, chamar)
        aprovadas = lote_x.revisar(pasta, lote, chamar)
    except lote_x.ADIAM:
        raise
    except Exception:
        fechar(novos, [])
        raise
    return fechar(novos, aprovadas)


def _depois_do_aviso(item, anterior):
    try:
        return guarda.momento(item["rascunhado_em"]) > guarda.momento(anterior["quando"])
    except (KeyError, ValueError, AttributeError):
        return True


def avisar(persona, agora):
    pasta = guarda.pasta_privada(persona / "robo-coleta")
    local = leitor_vps.dia_dele(persona, agora)
    if local.hour < AVISA_A_PARTIR_DAS:
        return 0
    frescos = {
        i["id"]: i
        for dia in (local.date() - timedelta(days=1), local.date())
        for i in _do_dia(pasta, dia.isoformat())["sininho"]
        if guarda.momento(i["publicado_em"]) + VALIDADE_NA_ABA > agora
    }
    anterior = leitor_vps._ler_json(pasta / "aviso.json")
    avisados = set(anterior.get("avisados", []))
    novos = [n for n, item in frescos.items() if n not in avisados and _depois_do_aviso(item, anterior)]
    if novos:
        aviso = {"quando": agora.isoformat(), "ids": novos, "avisados": list(frescos)}
        guarda.trocar(pasta / "aviso.json", json.dumps(aviso, indent=1))
    return len(novos)


def medianas(pasta):
    minutos = [
        (guarda.momento(i["rascunhado_em"]) - guarda.momento(i["publicado_em"])).total_seconds() / 60
        for arquivo in sorted((pasta / "rascunhos").glob("*.json"))
        for i in leitor_vps._ler_json(arquivo).get("sininho", [])
    ]
    return [f"do post ao rascunho: mediana {statistics.median(minutos):.0f} min em {len(minutos)}"] if minutos else []


def main(lista=None):
    analisador = argparse.ArgumentParser(prog="python -m scripts.coletor.rascunhos_x")
    analisador.add_argument("--pasta", type=Path, default=leitor_vps.PERSONA)
    pasta = analisador.parse_args(lista).pasta
    with guarda.tranca(pasta / "robo-coleta"):
        print("posts com rascunho:", rascunhar(pasta, datetime.now(UTC)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
