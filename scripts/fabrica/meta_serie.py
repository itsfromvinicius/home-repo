import hashlib
import json

from scripts.fabrica.medicao import instante, percentil


def resumo(objeto):
    canonico = json.dumps(objeto, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonico.encode()).hexdigest()[:16]


def lista(valor):
    return valor if isinstance(valor, list) else []


def erros_perdidos(item):
    esperados, detectados = item.get("erros_esperados"), item.get("erros_detectados")
    return sorted({str(um) for um in lista(esperados)} - {str(um) for um in lista(detectados)})


def falhas_conhecidas(entrada):
    serie = lista(entrada.get("serie")) if isinstance(entrada, dict) else []
    achadas = []
    for item in (um for um in serie if isinstance(um, dict)):
        nome = f"PR {item.get('pr')} {item.get('sha')}"
        for uma in lista(item.get("tentativas")):
            if isinstance(uma, dict) and uma.get("resultado") == "falha":
                achadas.append(f"{nome}: falha na tentativa {uma.get('numero')}")
        achadas += [f"{nome}: erro obrigatório não detectado: {erro}" for erro in erros_perdidos(item)]
    return list(dict.fromkeys(achadas))


def normalizar_tentativa(uma):
    datas = {campo: uma[campo] and instante(uma[campo]).isoformat() for campo in ("criada", "fim")}
    return {**uma, **datas}


def normalizar(item):
    unicas = {resumo(t): t for t in map(normalizar_tentativa, item["tentativas"])}
    return {
        **item,
        "erros_esperados": sorted(set(item["erros_esperados"])),
        "erros_detectados": sorted(set(item["erros_detectados"])),
        "tentativas": sorted(unicas.values(), key=lambda t: (t["numero"], resumo(t))),
    }


def juntar(serie):
    unicos = {resumo(um): um for um in map(normalizar, serie)}
    return sorted(unicos.values(), key=lambda um: (um["pr"], um["sha"], resumo(um)))


def lacunas_das_tentativas(nome, tentativas, janela):
    if not tentativas:
        return [f"{nome}: sem tentativa"]
    lacunas = []
    if [t["numero"] for t in tentativas] != list(range(1, len(tentativas) + 1)):
        lacunas.append(f"{nome}: tentativa ausente ou em conflito")
    inicio, fim = (instante(janela[campo]) for campo in ("inicio", "fim"))
    anterior = None
    for t in tentativas:
        onde = f"{nome} tentativa {t['numero']}"
        lacunas += [f"{onde}: sem {campo}" for campo in ("fim", "resultado", "custo") if t[campo] is None]
        criada = instante(t["criada"])
        acabou = instante(t["fim"]) if t["fim"] else criada
        if acabou < criada or (anterior and criada < anterior):
            lacunas.append(f"{onde}: horários invertidos")
        if not (inicio <= criada <= fim and inicio <= acabou <= fim):
            lacunas.append(f"{onde}: fora da janela")
        anterior = criada
    return lacunas


def medir_item(meta, item):
    tentativas = item["tentativas"]
    if meta["medida"] == "valor":
        valores = [t["valor"] for t in tentativas]
        if not valores or None in valores:
            return None
        return max(valores) if meta["sentido"] == "teto" else min(valores)
    if not tentativas or not tentativas[-1]["fim"]:
        return None
    gasto = (instante(tentativas[-1]["fim"]) - instante(tentativas[0]["criada"])).total_seconds()
    return gasto if gasto >= 0 else None


def substituido(item, por_sha, ordem):
    novo = por_sha.get(item["substituido_por"])
    ultima = item["tentativas"][-1] if item["tentativas"] else None
    if not novo or not ultima or ultima["resultado"] != "cancelada" or not ultima["fim"] or not novo["tentativas"]:
        return False
    if ordem.index(novo["sha"]) <= ordem.index(item["sha"]):
        return False
    nasceu = instante(novo["tentativas"][0]["criada"])
    return instante(item["tentativas"][0]["criada"]) < nasceu <= instante(ultima["fim"])


def dentro(meta, valor):
    return valor <= meta["limite"] if meta["sentido"] == "teto" else valor >= meta["limite"]


def avaliar_item(entrada, item, por_sha, ordem):
    meta, janela = entrada["meta"], entrada["janela"]
    nome = f"PR {item['pr']} {item['sha']}"
    fora = substituido(item, por_sha, ordem)
    lacunas = lacunas_das_tentativas(nome, item["tentativas"], janela)
    valor = medir_item(meta, item)
    if valor is None:
        lacunas.append(f"{nome}: sem {'valor' if meta['medida'] == 'valor' else 'duração'}")
    final = item["tentativas"][-1]["resultado"] if item["tentativas"] else None
    if final == "cancelada" and not fora:
        lacunas.append(f"{nome}: cancelada sem substituição comprovada")
    if item["substituido_por"] and not fora:
        lacunas.append(f"{nome}: substituição não comprovada")
    atingiu = final == "sucesso" and valor is not None and dentro(meta, valor) and not erros_perdidos(item)
    return {"pr": item["pr"], "sha": item["sha"], "valor": valor, "atingiu": atingiu, "substituido": fora}, lacunas


def ausencias(elegiveis, serie):
    esperados = [(um["pr"], sha) for um in elegiveis for sha in um["shas"]]
    vistos = [(um["pr"], um["sha"]) for um in serie]
    lacunas = [f"PR {um['pr']}: sem SHA elegível" for um in elegiveis if not um["shas"]]
    lacunas += [f"PR {pr} {sha}: elegível ausente da série" for pr, sha in esperados if (pr, sha) not in vistos]
    lacunas += [f"PR {pr} {sha}: na série sem ser elegível" for pr, sha in vistos if (pr, sha) not in esperados]
    lacunas += [f"PR {pr} {sha}: dois registros diferentes" for pr, sha in set(vistos) if vistos.count((pr, sha)) > 1]
    prs = [um["pr"] for um in elegiveis]
    if len(prs) != len(set(prs)) or len(esperados) != len(set(esperados)):
        lacunas.append("elegíveis repetidos")
    return lacunas


def avaliar_serie(entrada):
    serie = juntar(entrada["serie"])
    ordens = {um["pr"]: um["shas"] for um in entrada["elegiveis"]}
    lacunas = ausencias(entrada["elegiveis"], serie)
    itens = []
    for item in serie:
        ordem = ordens.get(item["pr"], [])
        if item["sha"] not in ordem:
            continue
        por_sha = {um["sha"]: um for um in serie if um["pr"] == item["pr"] and um["sha"] in ordem}
        avaliado, faltas = avaliar_item(entrada, item, por_sha, ordem)
        itens.append(avaliado)
        lacunas += faltas
    if instante(entrada["janela"]["fim"]) > instante(entrada["estado"]["agora"]):
        lacunas.append("a janela ainda não fechou")
    if len(ordens) < entrada["amostra_minima"]:
        lacunas.append(f"amostra pequena: {len(ordens)} PRs de {entrada['amostra_minima']}")
    repetidos = sorted(set(entrada["baseline"]["casos"]) & {um["sha"] for um in serie})
    lacunas += [f"{sha}: caso do baseline usado na validação" for sha in repetidos]
    perdidos = any(map(erros_perdidos, serie))
    lacunas = sorted(set(lacunas))
    return {"itens": itens, "lacunas": lacunas, "dados": resumo(serie), "serie": serie, "perdidos": perdidos}


def estatisticas(serie, itens):
    valores = [um["valor"] for um in itens if um["valor"] is not None and not um["substituido"]]
    tentativas = [t for um in serie for t in um["tentativas"]]
    custos = [t["custo"] for t in tentativas if t["custo"] is not None]
    foras = {(um["pr"], um["sha"]) for um in itens if um["substituido"]}
    canceladas = [(um["pr"], um["sha"]) for um in serie for t in um["tentativas"] if t["resultado"] == "cancelada"]
    return {
        "p50": percentil(valores, 50),
        "p90": percentil(valores, 90),
        "maximo": max(valores, default=None),
        "minimo": min(valores, default=None),
        "cancelamentos": len(canceladas),
        "cancelamentos_excluidos": sum(1 for chave in canceladas if chave in foras),
        "custo": sum(custos),
        "custo_parcial": len(custos) < len(tentativas),
    }
