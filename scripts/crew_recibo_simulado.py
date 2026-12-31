def interromper(pedido):
    for execucao in pedido.get("execucoes", []):
        if execucao["estado"] not in ("aceito", "abandonado"):
            execucao["interrompida"] = True


def versao_do_conteudo(pedido, revisao):
    respostas = pedido.get("respostas", [])
    if respostas and respostas[-1]["versao"] == revisao:
        if "alterado_em" in pedido:
            if pedido["alterado_em"] < revisao:
                return pedido["alterado_em"]
        elif pedido.get("versao") == revisao:
            return revisao
    raise ValueError("registre uma resposta para o conteúdo atual")


def como_sair(pedido):
    revisao = next(e["revisao"] for e in pedido["execucoes"] if e["estado"] == "incerto")
    return (
        "se continuar incerto depois de conferir, desista da tentativa: "
        f"crew.py intencoes simular {pedido['id']} --versao {revisao} abandonar --prova <onde se decidiu não repetir>"
    )


def reservar(pedido, a, agora):
    if not (a.autorizacao or "").strip():
        raise ValueError("a reserva exige --autorizacao anterior, não uma escolha de planejamento")
    conteudo = versao_do_conteudo(pedido, a.revisao)
    anteriores = pedido.setdefault("execucoes", [])
    if any(e["estado"] == "incerto" for e in anteriores):
        raise ValueError(f"confira o início incerto da revisão anterior; {como_sair(pedido)}")
    chave = dict(
        projeto=pedido["projeto"],
        pedido=pedido["id"],
        repo=pedido.get("repo"),
        issue=pedido.get("issue"),
        etapa="simulação",
        conteudo=conteudo,
        revisao=a.revisao,
        tentativa=1,
    )
    execucao = dict(
        autoria_verificada=False,
        revisao=a.revisao,
        estado="reservado",
        chave=chave,
        autorizacao=a.autorizacao,
        reservado_em=agora(),
    )
    anteriores.append(execucao)
    return execucao


def id_inicio(pedido, execucao):
    return f"{pedido['id']}:{execucao['revisao']}"


def consultar(pedido, execucao):
    candidatos = [
        inicio
        for inicio in pedido.get("inicios_simulados", [])
        if inicio.get("id") == id_inicio(pedido, execucao) or inicio.get("chave") == execucao["chave"]
    ]
    if len(candidatos) > 1:
        return {}
    return candidatos[0] if candidatos else None


def corresponde(pedido, execucao, inicio):
    return (
        inicio is not None
        and inicio.get("id") == id_inicio(pedido, execucao)
        and inicio.get("chave") == execucao["chave"]
    )


def iniciar(pedido, execucao, agora):
    anterior = consultar(pedido, execucao)
    if anterior is not None:
        return anterior
    inicio = dict(id=id_inicio(pedido, execucao), chave=execucao["chave"], destinatario="simulado", quando=agora())
    pedido.setdefault("inicios_simulados", []).append(inicio)
    return inicio


def reconciliar(pedido, execucao, agora):
    inicio = consultar(pedido, execucao)
    execucao.setdefault("consultas", []).append(dict(quando=agora(), encontrado=inicio is not None))
    if corresponde(pedido, execucao, inicio):
        execucao.update(estado="aceito" if "aceite" in execucao else "iniciado", inicio=inicio)
    elif inicio is None and "inicio" not in execucao:
        execucao["estado"] = "reservado"
    else:
        execucao["estado"] = "incerto"


def confirmado(pedido, execucao):
    return corresponde(pedido, execucao, execucao.get("inicio")) and corresponde(
        pedido, execucao, consultar(pedido, execucao)
    )


def pode_fechar(pedido):
    execucoes = pedido.get("execucoes", [])
    for execucao in execucoes:
        if execucao["estado"] in ("iniciado", "aceito") and not confirmado(pedido, execucao):
            execucao["estado"] = "incerto"
    return not any(e["estado"] == "incerto" for e in execucoes)


def abandonar(pedido, execucao, a, agora):
    if execucao["estado"] != "incerto" or a.queda or not (a.prova or "").strip():
        raise ValueError("abandono exige início incerto, consulta disponível e --prova da decisão")
    inicio = consultar(pedido, execucao)
    if corresponde(pedido, execucao, inicio) or (inicio is None and "inicio" not in execucao):
        raise ValueError("sem contradição: use conferir")
    execucao.update(estado="abandonado", abandono=dict(prova=a.prova, quando=agora()))


def entregar(pedido, execucao, a, ambiente):
    salvar, agora = ambiente
    if execucao["estado"] in ("incerto", "iniciado", "aceito"):
        if a.queda == "consulta":
            return
        if execucao["estado"] != "incerto":
            if not confirmado(pedido, execucao):
                execucao["estado"] = "incerto"
            return
        reconciliar(pedido, execucao, agora)
    if a.passo == "conferir" or execucao["estado"] != "reservado":
        return
    execucao["estado"] = "incerto"
    salvar()
    if a.queda == "antes":
        return
    inicio = iniciar(pedido, execucao, agora)
    salvar()
    if a.queda != "depois" and corresponde(pedido, execucao, inicio):
        execucao.update(estado="iniciado", inicio=inicio)


def aceitar(pedido, execucao, a, ambiente):
    salvar, agora = ambiente
    if execucao["estado"] != "iniciado" or not (a.prova or "").strip():
        raise ValueError("aceite exige início confirmado e --prova verificada")
    if not confirmado(pedido, execucao):
        execucao["estado"] = "incerto"
        salvar()
        raise ValueError("início incerto: confira o ID e a chave no destinatário")
    aceite = dict(inicio=execucao["inicio"]["id"], prova=a.prova, quando=agora())
    execucao.update(estado="aceito", aceite=aceite)


def simular(pedido, a, salvar, agora):
    execucao = next((e for e in pedido.get("execucoes", []) if e["revisao"] == a.revisao), None)
    if not execucao:
        if a.passo != "reservar":
            raise ValueError("não há reserva para esta revisão")
        execucao = reservar(pedido, a, agora)
    elif execucao["estado"] == "abandonado":
        raise ValueError("tentativa abandonada; consulte o histórico com listar")
    elif a.passo == "abandonar":
        abandonar(pedido, execucao, a, agora)
    elif execucao.get("interrompida") and a.passo != "conferir":
        raise ValueError("revisão interrompida; confira ou abandone o conflito com prova")
    elif a.passo == "aceitar":
        aceitar(pedido, execucao, a, (salvar, agora))
    elif a.passo in ("conferir", "entregar"):
        entregar(pedido, execucao, a, (salvar, agora))
    salvar()
    return execucao
