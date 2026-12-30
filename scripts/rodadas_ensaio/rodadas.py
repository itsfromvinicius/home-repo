import os

from scripts.rodadas_ensaio import lavish_falso

TIPOS = ("research", "prototype", "grilling", "task")
EXPERIMENTAIS = {"benchmark": "research"}
SIMULADO = ["evento do GitHub", "Lavish", "link da página", "toque do dono"]
EXECUTADO = ["lógica da página de Decisões", "estado em disco"]
NAO_EXECUTADO = ["gatilho real do GitHub Actions", "Lavish real", "VPS", "página no navegador"]


def processar(crew, evento):
    with crew.module("crew_fila").trancar(os.path.join(crew.STATE, "rodadas"), "rodadas", "o ensaio está trancado"):
        acao = {"abrir": abrir, "votar": agir, "pular": agir}.get(evento.get("acao"))
        try:
            if not acao:
                raise crew.Fail("rodadas", "ação desconhecida: %r" % evento.get("acao"))
            if evento.get("issue") in (None, ""):
                raise crew.Fail("rodadas", "o evento veio sem issue")
            recibo = acao(crew, evento)
            cartao = crew.module("crew_decisoes").cartao
            cartoes = [cartao(d, None) for d in decisoes_que_faltam(crew, evento["issue"])]
            lavish_falso.publicar(crew.STATE, evento["issue"], cartoes)
        except crew.Fail as e:
            recibo = dict(resultado="recusado", motivo=e.error)
        return dict(recibo, **intencao(evento), proxima=proxima(crew, evento.get("issue")))


def intencao(evento):
    return {campo: evento[campo] for campo in ("issue", "pergunta", "versao", "envio") if campo in evento}


def ident(issue, pergunta):
    return "%s/%s" % (issue, pergunta)


def tipo_de(crew, nome):
    tipo = EXPERIMENTAIS.get(nome, nome)
    if tipo not in TIPOS:
        raise crew.Fail("rodadas", "tipo desconhecido: %r" % nome)
    return dict(tipo_wayfinder=tipo, experimental=nome in EXPERIMENTAIS, modalidade=nome)


def preparar(crew, issue, pergunta):
    slide = dict(pergunta["slide"])
    crew.module("crew_slide").conferir(slide)
    if "prazo" in slide:
        slide["prazo"] = crew.module("crew_slide").conferir_prazo(slide["prazo"])
    titulo = slide.pop("pergunta")
    fixos = dict(id=ident(issue, pergunta["pergunta"]), issue=issue, versao_da_intencao=pergunta["versao"])
    return dict(slide, **tipo_de(crew, pergunta["tipo"]), **fixos, titulo=titulo, question=titulo)


def abrir(crew, evento):
    decisoes = crew.module("crew_decisoes")
    novas = [preparar(crew, evento["issue"], p) for p in evento["perguntas"]]
    atuais, gravadas = crew.decisions(), 0
    for nova in novas:
        if nova["versao_da_intencao"] <= atuais.get(nova["id"], {}).get("versao_da_intencao", 0):
            continue
        limpa = dict(decisoes.LIMPA, **dict.fromkeys(crew.module("crew_slide").CAMPOS))
        agora = decisoes.agora().isoformat()
        estado = dict(limpa, at=agora, reaberta_at=agora, status="open", answer=None, answered_at=None, depois=0)
        decisoes.gravar(dict(estado, **nova, worker="chief", para="dono"))
        gravadas += 1
    return dict(resultado="aberta", perguntas=gravadas)


def ja_usado(crew, envio):
    linhas = crew.jsonl_entries(crew.DECISIONS, crew.jsonl_lines(crew.DECISIONS))[0]
    return any(linha.get("evento") == envio for linha in linhas)


def conferir_envio(crew, evento):
    decisoes = crew.module("crew_decisoes")
    if not evento.get("envio"):
        raise crew.Fail("rodadas", "o evento veio sem id de envio")
    if ja_usado(crew, evento["envio"]):
        raise crew.Fail("rodadas", "envio repetido; nada foi gravado")
    d = decisoes.achar(ident(evento.get("issue"), evento.get("pergunta")))
    if evento.get("versao") != d["versao_da_intencao"]:
        raise crew.Fail("rodadas", "voto vencido: a pergunta está na versão %s" % d["versao_da_intencao"])
    decisoes.conferir_aberta(d, dict(versao=d["reaberta_at"]))
    return d


def agir(crew, evento):
    d = conferir_envio(crew, evento)
    decisoes = crew.module("crew_decisoes")
    pedido = dict(id=d["id"], versao=d["reaberta_at"])
    if evento["acao"] == "pular":
        decisoes.pular(dict(pedido, modo="depois"))
        decisoes.gravar(dict(id=d["id"], evento=evento["envio"]))
        return dict(resultado="pulado")
    salva = decisoes.responder(dict(pedido, opcao=evento.get("opcao"), evento=evento["envio"]))["respondida"]
    codigo = crew.module("crew_recibo").codigo(d["id"], salva["quando"], salva["resposta"])
    return dict(resultado="salvo", recibo=codigo, resposta=salva["resposta"])


def decisoes_que_faltam(crew, issue):
    abertas = [d for d in crew.module("crew_decisoes").separar()[0] if str(d.get("issue")) == str(issue)]
    return sorted(abertas, key=lambda d: d.get("depois") or 0)


def proxima(crew, issue):
    faltam = decisoes_que_faltam(crew, issue)
    return faltam[0]["id"].split("/", 1)[1] if faltam else None
