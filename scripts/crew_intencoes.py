import json
import os
import re
import unicodedata

Fail = None
crew = None

GERAL = "geral"
ABERTA = "aberta"
UNIDA = "unida"
FEITA = "feita"


def recusar(motivo):
    raise Fail("intencoes", motivo)


def chefes():
    return crew.module("crew_chefes")


def arquivo():
    return chefes().arquivo("intencoes.jsonl")


def chave_de_ligado():
    return chefes().arquivo("intencoes.ligado")


def projeto_de(nome):
    return (nome or "").strip().casefold()


def identidade():
    if os.environ.get("CREW_AGENT_NAME"):
        recusar("worker não grava no registro de pedidos: fale com o seu chief")
    chefe, projeto = (os.environ.get("CREW_CHEFE"), projeto_de(os.environ.get("CREW_PROJETO")))
    frentes = chefes().FRENTES
    if chefe in frentes:
        repos = [projeto_de(repo) for repo in frentes[chefe]]
        projeto = projeto or (repos[0] if len(repos) == 1 else None)
        if projeto and projeto != GERAL and (not repos or projeto in repos):
            return projeto
    elif projeto != GERAL and chefe in (None, "", chefes().SUPERIOR):
        if projeto or chefe:
            return projeto or GERAL
    recusar(
        "sem identidade de projeto válida: abra a entrada do projeto com CREW_PROJETO=<projeto> (o chief geral usa CREW_CHEFE=chief)"
    )


def so_o_geral(quem):
    if quem != GERAL:
        recusar("só o chief geral faz isto")


def norma(texto):
    decomposto = unicodedata.normalize("NFKD", texto.casefold())
    return " ".join(re.findall(r"\w+", "".join(c for c in decomposto if not unicodedata.combining(c))))


def ler():
    pedidos = {}
    for linha in crew.jsonl_lines(arquivo()):
        try:
            pedido = json.loads(linha)
            if pedido["id"] in pedidos:
                recusar("ID repetido no registro de pedidos; não gravei nada")
            pedidos[pedido["id"]] = pedido
        except (ValueError, KeyError, TypeError):
            recusar("há linha ilegível em %s: não gravei nada por cima; conserte o arquivo" % arquivo())
    return pedidos


def gravar(pedidos):
    crew.write_text(arquivo(), "".join(json.dumps(p, ensure_ascii=False) + "\n" for p in pedidos.values()))


def mudar(pedido, **campos):
    pedido.update(campos, versao=pedido["versao"] + 1)
    return pedido


def fala_de(a, quem):
    if not a.fala.strip() or not norma(a.texto):
        recusar("--fala ou --texto vazio")
    return dict(id=a.fala.strip(), texto=a.texto, por=quem)


def dono_da_fala(pedidos, ident):
    return next(
        (p for p in pedidos.values() if p["estado"] != UNIDA and any(f["id"] == ident for f in p["falas"])), None
    )


def abertos(pedidos, projeto):
    return [p for p in pedidos.values() if p["estado"] == ABERTA and p["projeto"] == projeto]


def com_o_texto(pedidos, projeto, texto):
    return next((p for p in abertos(pedidos, projeto) if norma(p["texto"]) == norma(texto)), None)


def resposta(pedido, como=None):
    feito = dict(ok=True, id=pedido["id"], versao=pedido["versao"], issue=pedido["issue"])
    feito["execucoes"] = pedido.get("execucoes", [])
    feito["respostas"] = pedido.get("respostas", [])
    return dict(feito, como=como) if como else feito


def do_pedido(pedidos, quem, ident):
    pedido = pedidos.get(ident.upper())
    if not pedido or quem not in (GERAL, pedido["projeto"]):
        recusar("não há pedido %s no seu projeto; veja `crew.py intencoes listar`" % ident)
    return pedido


def conferir_versao(pedido, versao):
    if versao != pedido["versao"]:
        recusar("%s está na versão %d, não na %d; releia com `listar`" % (pedido["id"], pedido["versao"], versao))
    if pedido["estado"] != ABERTA:
        recusar("%s já está %s" % (pedido["id"], pedido["estado"]))


def projeto_do(a, quem):
    projeto = projeto_de(a.projeto)
    if quem == GERAL:
        if projeto in ("", GERAL):
            recusar("o chief geral diz o projeto do pedido: --projeto <projeto>")
        return projeto
    if projeto and projeto != quem:
        recusar("a entrada de %s não propõe pedido de %s" % (quem, a.projeto))
    return quem


def novo(pedidos, a, projeto, fala):
    ident = "I%d" % (len(pedidos) + 1)
    pedidos[ident] = dict(
        id=ident,
        versao=1,
        alterado_em=1,
        estado=ABERTA,
        projeto=projeto,
        frente=a.frente,
        repo=a.repo,
        texto=a.texto,
        falas=[fala],
        issue=None,
        recibo=None,
    )
    return pedidos[ident]


def julgado(pedidos, a, projeto):
    candidatos = abertos(pedidos, projeto)
    if a.juizo and a.juizo != "nova":
        achado = next((p for p in candidatos if p["id"] == a.juizo.upper()), None)
        if not achado:
            recusar("%s não é um pedido aberto de %s" % (a.juizo, projeto))
        if not (a.confirmacao or "").strip() or a.versao is None:
            return None, True
        conferir_versao(achado, a.versao)
        return achado, False
    visto = a.juizo == "nova" and {p["id"] for p in candidatos} <= {v.upper() for v in a.vista or []}
    return None, bool(candidatos) and not visto


def repetida(pedido, quem, projeto):
    if pedido["projeto"] != projeto:
        onde = pedido["id"] + " de " + pedido["projeto"] if quem == GERAL else "um pedido de outro projeto"
        recusar("esta fala já está em %s: nada foi criado; quem resolve é o chief geral" % onde)
    return resposta(pedido, "mesma fala")


def propor(pedidos, a, quem):
    projeto, fala = projeto_do(a, quem), fala_de(a, quem)
    antes = dono_da_fala(pedidos, fala["id"])
    if antes:
        return repetida(antes, quem, projeto)
    pedido, como = com_o_texto(pedidos, projeto, a.texto), "texto igual"
    if not pedido:
        pedido, perguntar = julgado(pedidos, a, projeto)
        como = "julgada a mesma"
        if perguntar:
            candidatas = [dict(id=p["id"], texto=p["texto"], versao=p["versao"]) for p in abertos(pedidos, projeto)]
            return dict(
                ok=True,
                id=None,
                como="julgar",
                candidatas=candidatas,
                pergunta="É o mesmo pedido? Confirme com a pessoa antes de juntar.",
            )
        if pedido:
            fala["confirmacao"] = a.confirmacao
    if pedido:
        mudar(pedido, falas=pedido["falas"] + [fala])
    else:
        pedido, como = novo(pedidos, a, projeto, fala), "nova"
    gravar(pedidos)
    return resposta(pedido, como)


def alterar(pedidos, a, quem):
    pedido, fala = do_pedido(pedidos, quem, a.id), fala_de(a, quem)
    antes = dono_da_fala(pedidos, fala["id"])
    if antes:
        if antes is pedido and pedido["texto"] == a.texto:
            return resposta(pedido, "mesma fala")
        onde = antes["id"] if quem in (GERAL, antes["projeto"]) else "um pedido de outro projeto"
        recusar("a fala %s já está em %s; mande a fala nova" % (fala["id"], onde))
    conferir_versao(pedido, a.versao)
    igual = com_o_texto(pedidos, pedido["projeto"], a.texto)
    if igual and igual is not pedido:
        recusar("%s já pede o mesmo texto; o chief geral une os dois" % igual["id"])
    crew.module("crew_recibo_simulado").interromper(pedido)
    mudar(pedido, texto=a.texto, falas=pedido["falas"] + [fala], alterado_em=pedido["versao"] + 1)
    gravar(pedidos)
    return resposta(pedido)


def responder(pedidos, a, quem):
    pedido = do_pedido(pedidos, quem, a.id)
    conferir_versao(pedido, a.versao)
    crew.module("crew_recibo_simulado").interromper(pedido)
    pedido.setdefault("alterado_em", pedido["versao"])
    mudar(pedido)
    pedido.setdefault("respostas", []).append(
        dict(
            evento="recebida",
            autoria_verificada=False,
            versao=pedido["versao"],
            escolha=a.escolha,
            nota=a.nota,
            por=quem,
            quando=crew.now(),
        )
    )
    gravar(pedidos)
    return resposta(pedido)


def despachar(pedidos, a, quem):
    so_o_geral(quem)
    pedido = do_pedido(pedidos, quem, a.id)
    conferir_versao(pedido, a.versao)
    if a.issue <= 0:
        recusar("--issue é o número da issue")
    if pedido["issue"] == a.issue:
        return resposta(pedido)
    if pedido["issue"]:
        recusar("%s já é o trabalho da issue #%d" % (pedido["id"], pedido["issue"]))
    outro = next((p for p in pedidos.values() if p["estado"] != UNIDA and p["issue"] == a.issue), None)
    if outro:
        recusar("a issue #%d já é do pedido %s" % (a.issue, outro["id"]))
    mudar(pedido, issue=a.issue)
    gravar(pedidos)
    return resposta(pedido)


def unir(pedidos, a, quem):
    so_o_geral(quem)
    pedido, destino = do_pedido(pedidos, quem, a.id), do_pedido(pedidos, quem, a.em)
    if pedido is destino:
        recusar("--em é outro pedido")
    conferir_versao(pedido, a.versao)
    conferir_versao(destino, destino["versao"])
    if pedido["projeto"] != destino["projeto"]:
        recusar("projetos diferentes não se unem")
    if not (a.confirmacao or "").strip():
        recusar("falta --confirmacao da pessoa")
    if pedido.get("respostas"):
        recusar("preserve o pedido com respostas como destino da união")
    mudar(destino, falas=destino["falas"] + pedido["falas"], issue=destino["issue"] or pedido["issue"])
    cancelar = pedido["issue"] if pedido["issue"] != destino["issue"] else None
    mudar(pedido, estado=UNIDA, unida_a=destino["id"], confirmacao=a.confirmacao)
    gravar(pedidos)
    return dict(resposta(destino), cancelar_issue=cancelar)


def fechar(pedidos, a, quem):
    so_o_geral(quem)
    pedido = do_pedido(pedidos, quem, a.id)
    conferir_versao(pedido, a.versao)
    ensaio = crew.module("crew_recibo_simulado")
    if not ensaio.pode_fechar(pedido):
        gravar(pedidos)
        recusar(f"confira o início incerto antes de fechar; {ensaio.como_sair(pedido)}")
    recibo = dict(
        id=pedido["id"],
        versao=pedido["versao"],
        issue=pedido["issue"],
        falas=pedido["falas"],
        nota=a.nota,
        autoria_verificada=False,
        quando=crew.now(),
    )
    mudar(pedido, estado=FEITA, recibo=recibo)
    gravar(pedidos)
    return dict(resposta(pedido), recibo=recibo)


def simular(pedidos, a, quem):
    so_o_geral(quem)
    pedido = do_pedido(pedidos, quem, a.id)
    conferir_versao(pedido, pedido["versao"])
    try:
        execucao = crew.module("crew_recibo_simulado").simular(pedido, a, lambda: gravar(pedidos), crew.now)
    except ValueError as erro:
        recusar(str(erro))
    return dict(ok=True, simulado=True, autoria_verificada=False, execucao=execucao)


ACOES = dict(
    simular=simular, responder=responder, propor=propor, alterar=alterar, despachar=despachar, unir=unir, fechar=fechar
)


def trocar_chave(quem, ligar):
    so_o_geral(quem)
    if ligar:
        crew.write_text(chave_de_ligado(), crew.now())
    elif os.path.exists(chave_de_ligado()):
        os.remove(chave_de_ligado())
    return dict(ok=True, ligado=ligar)


def listar(quem):
    vistos = [p for p in ler().values() if quem in (GERAL, p["projeto"])]
    return dict(ok=True, ligado=os.path.exists(chave_de_ligado()), pedidos=vistos)


def comando(a):
    quem = identidade()
    if a.acao == "listar":
        return listar(quem)
    with crew.module("crew_fila").trancar(arquivo(), "intencoes", "o registro de pedidos está trancado"):
        if a.acao in ("ligar", "desligar"):
            return trocar_chave(quem, a.acao == "ligar")
        if not os.path.exists(chave_de_ligado()):
            recusar("o registro de pedidos está desligado; o chief geral liga com `crew.py intencoes ligar`")
        return ACOES[a.acao](ler(), a, quem)


def registrar(sub):
    s = sub.add_parser(
        "intencoes", help="registro único de pedidos da conversa geral e da entrada do projeto (desligado)"
    )
    s.set_defaults(fn=lambda a: crew.module("crew_intencoes").comando(a))
    acoes = s.add_subparsers(dest="acao", required=True)
    for nome in ("ligar", "desligar", "listar"):
        acoes.add_parser(nome)
    p = acoes.add_parser("propor")
    p.add_argument("--projeto")
    p.add_argument("--frente")
    p.add_argument("--repo")
    p.add_argument("--juizo", help="nova, ou o id do pedido aberto que é o mesmo")
    p.add_argument("--vista", action="append", help="com --juizo nova: cada candidata que você leu")
    alt = acoes.add_parser("alterar")
    for com_texto in (p, alt):
        com_texto.add_argument("--fala", required=True, help="id da mensagem de origem")
        com_texto.add_argument("--texto", required=True)
    d = acoes.add_parser("despachar")
    d.add_argument("--issue", type=int, required=True, help="a issue já aberta, com o id do pedido no corpo")
    u = acoes.add_parser("unir")
    u.add_argument("--em", required=True, help="o pedido que fica")
    for acao in (p, u):
        acao.add_argument("--confirmacao", help="id da mensagem em que a pessoa confirma a equivalência")
    p.add_argument("--versao", type=int, help="versão da candidata confirmada")
    ensaio = acoes.add_parser("simular", help="recibo com destinatário fictício, sem executar produto")
    ensaio.add_argument("id")
    versao = ensaio.add_mutually_exclusive_group(required=True)
    versao.add_argument("--versao", dest="revisao", type=int, help="versão da resposta")
    versao.add_argument("--revisao", type=int, help="nome antigo de --versao")
    ensaio.add_argument("passo", choices=("reservar", "entregar", "conferir", "aceitar", "abandonar"))
    ensaio.add_argument("--autorizacao")
    ensaio.add_argument("--queda", choices=("antes", "depois", "consulta"))
    ensaio.add_argument("--prova")
    r = acoes.add_parser("responder")
    r.add_argument("--escolha", required=True)
    r.add_argument("--nota", default="")
    f = acoes.add_parser("fechar")
    f.add_argument("--nota", required=True, help="o que foi entregue e onde conferir")
    for de_um in (alt, d, u, f, r):
        de_um.add_argument("id")
        de_um.add_argument("--versao", type=int, required=True)
