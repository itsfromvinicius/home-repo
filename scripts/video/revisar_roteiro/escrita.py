import hashlib
from pathlib import Path

from scripts.video.escrita import avaliacao
from scripts.video.revisar_roteiro import comparar, guarda, ler

CRITERIOS = {
    "conjunto": ("gancho", "valor", "opinião do dono", "público", "coerência", "promessa", "fechamento"),
    "titulo": ("gancho", "clareza", "promessa"),
    "cena": ("valor", "coerência", "junção", "público"),
    "legenda": ("clareza", "coerência"),
    "narracao": ("clareza", "voz do dono", "opinião do dono", "junção", "fluidez em voz alta"),
}


def falas(cena):
    return [i["en"] for i in ler.frases(cena)]


def pecas(roteiro):
    cenas = roteiro["cenas"]
    yield "roteiro", "conjunto", "\n".join(f for c in cenas for f in falas(c)), cenas[0]["id"]
    if roteiro["titulo"]:
        yield "titulo", "titulo", roteiro["titulo"], cenas[0]["id"]
    for c in cenas:
        yield "titulo/" + c["id"], "titulo", c["en"], c["id"]
        yield "cena/" + c["id"], "cena", "\n".join(falas(c)), c["id"]
        for tipo, i in comparar.linhas(c):
            if tipo in ler.FALADAS:
                yield i["id"], "narracao", i["en"], c["id"]
            elif tipo == "legenda":
                yield i["id"], "legenda", i["pt"], c["id"]


def juncao(anterior, seguinte):
    if not anterior or not seguinte:
        return None
    if ler.limpo(anterior).casefold() == ler.limpo(seguinte).casefold():
        return "A mesma fala aparece nos dois lados. Confira se a repetição é intencional."
    return None


def contexto(pecas_do_texto, gravado):
    saida = {}
    for tipo in ("cena", "narracao"):
        fila = [(id_, texto) for id_, t, texto, _ in pecas_do_texto if t == tipo]
        for n, (id_, texto) in enumerate(fila):
            anterior = fila[n - 1][1].splitlines()[-1] if n else gravado
            seguinte = fila[n + 1][1].splitlines()[0] if n + 1 < len(fila) else None
            linhas = texto.splitlines()
            saida[id_] = {
                "anterior": anterior,
                "proxima": seguinte,
                "gravada": not n and bool(gravado),
                "entrada": juncao(anterior, linhas[0]),
                "saida": juncao(linhas[-1], seguinte),
            }
    return saida


def conferir(dados):
    alvos = [p for p in dados["pecas"] if p["tipo"] not in ("cena", "conjunto")]
    chaves = {p["id"]: p["chave"] for p in avaliacao.relatorio(dados)["pecas"]}
    for a in avaliacao.do_codigo(dict(dados, pecas=alvos), "roteiro"):
        atual = dict(a, chave=chaves[a["peca"]])
        if atual not in dados["avaliacoes"]:
            dados["avaliacoes"].append(atual)


def ler_versao(caminho):
    bruto = Path(caminho).read_bytes()
    return ler.ler_texto(bruto.decode("utf-8")), hashlib.sha256(bruto).hexdigest()


def entrada(roteiro, versao, gravado):
    itens = list(pecas(roteiro))
    dados = {
        "versao": versao,
        "formato": "roteiro",
        "contexto": hashlib.sha256(gravado.encode()).hexdigest(),
        "regras": "roteiro-v1:" + ler.resumo_sha(CRITERIOS),
        "avaliacoes": [],
        "notas": [],
        "pecas": [{"id": id_, "tipo": tipo, "texto": texto} for id_, tipo, texto, _ in itens],
    }
    return dados, contexto(itens, gravado)


def vigentes(roteiro, versao, gravado):
    dados, _ = entrada(roteiro, versao, gravado)
    prefixo = "escrita-" + avaliacao.chave(dados) + "-"
    return {prefixo + p["id"]: p for p in dados["pecas"]}


def registros(parecer, grupo):
    if grupo in parecer:
        return parecer[grupo]
    try:
        return [r for p in parecer.get("pecas", []) for r in p.get(grupo, [])]
    except (AttributeError, TypeError) as erro:
        raise ler.ErroDeRoteiro("peças inválidas no parecer") from erro


def aplicar_parecer(dados, parecer):
    if parecer is None:
        return "Sem parecer anterior."
    if not isinstance(parecer, dict):
        raise ler.ErroDeRoteiro("o parecer precisa ser um objeto JSON")
    if any(parecer.get(k) != dados[k] for k in ("versao", "contexto", "formato", "regras")):
        return "Parecer vencido ou incompleto. O original foi preservado; as notas não foram aplicadas."
    for grupo in ("avaliacoes", "notas"):
        itens = registros(parecer, grupo)
        if not isinstance(itens, list) or not all(isinstance(r, dict) for r in itens):
            raise ler.ErroDeRoteiro(f"lista inválida: {grupo}")
        dados[grupo] = itens.copy()
    if "papel" in parecer:
        dados["papel"] = parecer["papel"]
    return "Parecer da mesma versão e contexto."


def notas_do_dono(disco, rel, notas):
    for p in rel["pecas"]:
        id_ = f"escrita-{rel['chave']}-{p['id']}"
        nota = disco.get("notas", {}).get(id_)
        if not nota:
            continue
        notas[:] = [n for n in notas if (n.get("chave"), n.get("criterio")) != (p["chave"], "geral")]
        valor = nota["texto"].removeprefix(f"Escrita · {p['id']} · ")
        if not nota.get("apagada") and valor in ("0", "1", "2", "3", "4", "5"):
            notas.append(
                {"peca": p["id"], "chave": p["chave"], "criterio": "geral", "nota": int(valor), "origem": "dono"}
            )


def historico_da_pagina(pagina):
    return {
        "tem_anterior": pagina["comparado"],
        "sairam": pagina["saiu"],
        "pedidos": pagina["pedidos"],
        "cenas": [{"id": c["id"], "estado": c.get("estado"), "antes": c.get("antes", [])} for c in pagina["cenas"]],
    }


def relatorio(caminho, pagina, gravado, parecer):
    roteiro, versao = ler_versao(caminho)
    if list(pecas(roteiro)) != list(pecas(pagina)):
        raise ler.ErroDeRoteiro("o roteiro mudou durante a leitura; gere de novo")
    dados, juntas = entrada(roteiro, versao, gravado)
    historico = aplicar_parecer(dados, parecer)
    disco = guarda.ler(guarda.pasta_padrao(), pagina["chave"])
    if not guarda.valido(disco):
        raise ler.ErroDeRoteiro("guarda-notas inválido; preserve o histórico antes de continuar")
    conferir(dados)
    cache = {}
    if disco.get("notas"):
        notas_do_dono(disco, avaliacao.relatorio(dados, cache), dados["notas"])
    resultado = avaliacao.relatorio(dados, cache)
    resultado.update(
        contexto=dados["contexto"],
        regras=dados["regras"],
        historico=historico,
        audio_ouvido=False,
        comparacao=historico_da_pagina(pagina),
        escala=avaliacao.ESCALA,
    )
    for p, (_, tipo, _, cena) in zip(resultado["pecas"], pecas(roteiro), strict=True):
        p.update(cena=cena, criterios=CRITERIOS[tipo], juncao=juntas.get(p["id"]))
    return resultado
