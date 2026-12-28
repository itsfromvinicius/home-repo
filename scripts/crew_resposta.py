Fail = None
crew = None

JA_RESPONDIDA = "%s was already answered: "


def fechar(id_na_vps, resposta):
    with crew.module("crew_fila").trancar(crew.DECISIONS, "answer", "a lista de perguntas está trancada"):
        entrada = crew.decisions().get(id_na_vps, {})
        em_curso = entrada.get("entrega") == "indo" and entrada.get("via") != "pagina"
        if entrada.get("status") != "open" and not em_curso:
            return
        decisoes = crew.module("crew_decisoes")
        decisoes.gravar(
            dict(
                decisoes.LIMPA,
                id=id_na_vps,
                status="answered",
                entrega="feita",
                answered_at=decisoes.agora().isoformat(),
                answer=resposta,
            )
        )
    crew.emit("decision_answered", entrada["worker"], id=id_na_vps, answer=resposta)


def fechar_respondidas(maquina, eventos, pedidos):
    mapa = crew.module("crew_frota").pedidos_de(maquina)
    abertas = {p.get("id") for p in pedidos or [] if isinstance(p, dict)}
    for evento in eventos:
        local = evento.get("id")
        if evento["kind"] == "decision_answered" and local in mapa and local not in abertas:
            fechar(mapa[local], evento.get("answer"))


def levar(maquina, id_na_vps, local, a):
    texto, ditado = a.answer, getattr(a, "ditado", None)
    if (ditado or crew.module("crew_ditado").inferido(texto)) == id_na_vps:
        ditado = local
    opcoes = ["--ditado", ditado] if ditado else []
    try:
        return crew.module("crew_frota").repassar(maquina, ["answer", *opcoes, "--", local, texto])
    except Fail as erro:
        _, ja_respondida, recebida = erro.error.partition(JA_RESPONDIDA % local)
        if not ja_respondida:
            raise
        recebida = recebida.removesuffix(" (delivery did not finish: repeat the same answer)")
        if recebida != texto:
            fechar(id_na_vps, recebida)
            raise
        return dict(ok=True, maquina=maquina, note="o %s já tinha recebido esta resposta" % maquina)


def avisar_la(maquina, local, worker, texto):
    recado = "Decisão %s: %s" % (local, texto)
    return crew.module("crew_frota").repassar(maquina, ["tell", "--", worker, recado]).get("note")


def responder_la(maquina, local, worker, texto):
    try:
        volta = crew.module("crew_frota").repassar(maquina, ["answer", "--", local, texto])
    except Fail as erro:
        if JA_RESPONDIDA % local not in erro.error:
            raise
        return avisar_la(maquina, local, worker, texto)
    return avisar_la(maquina, local, worker, texto) if volta.get("repetida") else volta.get("note")
