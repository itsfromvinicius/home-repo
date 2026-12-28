from scripts.fabrica.medicao import instante


def tetos_atingidos(entrada):
    limites, estado = entrada["limites"], entrada["estado"]
    tentadas = sum(1 for um in entrada["historico"] if um["acao"])
    atingidos = {
        "tentativas": tentadas >= limites["tentativas"],
        "tempo": instante(estado["agora"]) >= instante(limites["prazo"]),
        "orçamento": estado["gasto"] >= limites["orcamento"],
    }
    return [nome for nome, chegou in atingidos.items() if chegou]


def encerrar(motivo, detalhe):
    return {"tipo": "encerrar", "motivo": motivo, "detalhe": detalhe}


def aguardar_dado_novo():
    return {"tipo": "aguardar_dado_novo", "detalhe": "estes dados já geraram ação ou encerramento"}


def parada(entrada, veredito, perdidos, iguais):
    if perdidos:
        return encerrar("qualidade", "erro obrigatório deixou de ser detectado")
    if veredito == "atingida":
        return encerrar("meta", "todas as PRs elegíveis da janela atingiram a meta")
    if any(um["encerrado"] for um in iguais):
        return aguardar_dado_novo()
    if entrada["estado"]["bloqueio"]:
        return encerrar("bloqueio", entrada["estado"]["bloqueio"])
    tetos = tetos_atingidos(entrada)
    return encerrar("teto", f"teto de {', '.join(tetos)}") if tetos else None


def proximo_passo(entrada, veredito, lida):
    iguais = [um for um in entrada["historico"] if um["dados"] == lida["dados"]]
    fim = parada(entrada, veredito, lida["perdidos"], iguais)
    if fim:
        return fim
    pendente = entrada["estado"]["pendente"]
    if pendente:
        return {"tipo": "aguardar_pendente", "acao": pendente, "detalhe": "há uma ação pendente"}
    if veredito == "inconclusiva":
        return {"tipo": "completar_dados", "detalhe": lida["lacunas"][0]}
    if any(um["acao"] for um in iguais):
        return aguardar_dado_novo()
    tentadas = {um["acao"] for um in entrada["historico"]}
    for uma in entrada["candidatas"]:
        if uma["id"] not in tentadas:
            return {"tipo": "propor", "acao": uma["id"], "hipotese": uma["hipotese"], "detalhe": uma["mudanca"]}
    return encerrar("bloqueio", "não há hipótese ainda não tentada")
