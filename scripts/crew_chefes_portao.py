import re

Fail = None
crew = None

MOTIVOS = re.compile(r"\s*(?:SEM VOLTA|DECISÃO DO DONO|PROBLEMA|RESUMO)\b")


def chefes():
    return crew.module("crew_chefes")


def recusar_ordem(eu, worker, repo=None):
    c = chefes()
    dono = c.dono_de(worker, repo)
    if eu != c.SUPERIOR and not c.ligado():
        raise Fail(
            "chefe",
            "o piloto está desligado: quem manda nos workers é o superior. Grave o seu arquivo da frente e pare",
        )
    if dono != eu:
        raise Fail(
            "chefe",
            '%s responde a %s, e você é %s: não mandei. Fale com o chefe dele: `crew.py tell %s "..."`. Só o superior troca o responsável: `crew.py chefes passar %s <worker>`'
            % (worker, dono, eu, dono, eu),
        )


def recusar_resposta(a, eu):
    pedido = crew.decisions().get(a.id.upper())
    if not pedido:
        return
    if crew.module("crew_conversa").para_of(pedido) == "dono":
        if eu != chefes().SUPERIOR:
            raise Fail("chefe", "%s é uma decisão do dono: só o superior fala com ele" % pedido["id"])
        return
    recusar_ordem(eu, pedido["worker"], pedido.get("repo"))


def dono_da_pr(alvo):
    slug_de = crew.module("crew_uma_revisao").repositorio
    repo = next(
        (
            nome
            for nome, dados in crew.load("repos.json").items()
            if (slug_de(dados.get("remote")) or "").lower() == alvo.slug
        ),
        None,
    )
    prs = crew.file_state(crew.module("crew_prs").arquivo()).get("prs", {}).get(repo, [])
    branch = next((pr["branch"] for pr in prs if pr["number"] == alvo.numero), None)
    if branch is None and chefes().ligado() and chefes().pelo_repo(repo) == chefes().FABRICA:
        raise Fail(
            "chefe",
            "ainda não sei de quem é %s: ela não está na lista de PRs abertas, que o vigia refaz a cada volta. Tente de novo em alguns minutos"
            % alvo.chave,
        )
    autor = crew.module("crew_prs").autores().get((repo, branch))
    return chefes().dono_de(autor or alvo.chave, repo)


def prs_do_spawn(a):
    etapas = crew.module("crew_etapas")
    etapa = etapas.desejada(a, a.type or crew.load("model_routing.json").get("default"))
    if etapa is None:
        return []
    if etapa == "review":
        return crew.module("crew_uma_revisao").do_campo(a)
    pedido = crew.file_text(a.request_file) if a.request_file else a.request
    alvo = etapas.escolher_alvo(a, "\n".join([pedido or "", a.done or "", *(a.context or [])]), etapa)
    return [alvo] if alvo else []


def recusar_abertura(a, eu):
    c = chefes()
    if eu != c.SUPERIOR and not c.ligado():
        raise Fail("chefe", "o piloto está desligado: quem abre worker é o superior")
    do_repo = c.pelo_repo(a.repo)
    livre = eu == c.FABRICA or (do_repo == c.FABRICA and eu != c.SUPERIOR and not c.FRENTES[eu])
    donos = [(a.repo, eu if livre else do_repo)] + [(alvo.chave, dono_da_pr(alvo)) for alvo in prs_do_spawn(a)]
    for alvo, dono in donos:
        if eu == c.SUPERIOR and c.caixa_viva(dono) == dono != eu:
            raise Fail(
                "chefe",
                'o superior abre frente, não worker: não abri. Mande o pedido à frente que cuida do assunto (%s é de %s): `crew.py chefes repassar <frente> --texto "..." --pronto "..."`'
                % (alvo, dono),
            )
        if dono != eu != c.SUPERIOR:
            raise Fail(
                "chefe",
                '%s é de %s, e você é %s: não abri. Mande a ele o que precisa ser feito: `crew.py tell %s "..."`'
                % (alvo, dono, eu, dono),
            )


def recusar_fala_com_o_dono(a, eu):
    if eu != chefes().SUPERIOR and (a.cmd == "dono" or crew.module("crew_conversa").destino(a) == "dono"):
        raise Fail(
            "chefe",
            'só o superior fala com o dono: mande a pergunta com a sua recomendação por `crew.py tell chief "..."`',
        )


def recusar_merge(a, eu):
    c = chefes()
    if eu == c.SUPERIOR:
        return
    if not c.ligado():
        raise Fail("chefe", "o piloto está desligado: quem junta PR é o superior")
    alvo = crew.module("crew_mesclar").alvo_de(a.alvo)
    dono = dono_da_pr(alvo)
    if dono != eu:
        raise Fail(
            "chefe",
            '%s é de %s, e você é %s: não juntei. Fale com ele: `crew.py tell %s "..."`' % (alvo.chave, dono, eu, dono),
        )
    if not a.cancelar:
        crew.module("crew_porta").conferir(dict(pr=alvo.chave, slug=alvo.slug, numero=alvo.numero, head=a.sha))


def recusa_na_hora(ficha):
    c = chefes()
    if (ficha.get("chefe") or c.SUPERIOR) == c.SUPERIOR:
        return None
    if not c.ligado():
        return "o piloto foi desligado depois do pedido de %s; quem junta agora é o superior" % ficha["chefe"]
    return crew.module("crew_porta").recusa(ficha)


def recusar_ordem_direta(a, eu):
    c = chefes()
    if a.name != c.SUPERIOR:
        recusar_ordem(eu, a.name)
    elif (
        a.cmd == "tell"
        and eu != c.SUPERIOR
        and c.ligado()
        and not (MOTIVOS.match(a.message) or getattr(a, "tipo", None))
        and not crew.module("crew_filtro").ligado()
    ):
        raise Fail(
            "chefe",
            "ao superior só sobem quatro coisas. Comece com SEM VOLTA, DECISÃO DO DONO, PROBLEMA ou RESUMO e junte os assuntos numa mensagem de até 5 linhas; o resto você decide",
        )


PORTAO = dict(
    tell=recusar_ordem_direta,
    close=recusar_ordem_direta,
    answer=recusar_resposta,
    mesclar=recusar_merge,
    spawn=recusar_abertura,
    ask=recusar_fala_com_o_dono,
    dono=recusar_fala_com_o_dono,
)


def conferir(a, eu):
    if a.cmd in PORTAO:
        PORTAO[a.cmd](a, eu)
