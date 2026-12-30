def interromper(pedido):
    for execucao in pedido.get("execucoes", []):
        if execucao["estado"] != "aceito":
            execucao["interrompida"] = True


def reservar(pedido, a, agora):
    if not (a.autorizacao or "").strip():
        raise ValueError("a reserva exige --autorizacao anterior, não uma escolha de planejamento")
    respostas = pedido.get("respostas", [])
    if not respostas or respostas[-1]["versao"] != a.revisao or a.revisao <= pedido.get("alterado_em", 0):
        raise ValueError("registre uma resposta para o conteúdo atual")
    anteriores = pedido.setdefault("execucoes", [])
    if any(e["estado"] == "incerto" for e in anteriores):
        raise ValueError("confira o início incerto da revisão anterior")
    chave = dict(
        projeto=pedido["projeto"],
        pedido=pedido["id"],
        repo=pedido.get("repo"),
        issue=pedido.get("issue"),
        etapa="simulação",
        conteudo=pedido.get("alterado_em", 1),
        revisao=a.revisao,
        tentativa=1,
    )
    execucao = dict(revisao=a.revisao, estado="reservado", chave=chave, autorizacao=a.autorizacao, reservado_em=agora())
    anteriores.append(execucao)
    return execucao


def consultar(pedido, execucao):
    return next((i for i in pedido.get("inicios_simulados", []) if i["chave"] == execucao["chave"]), None)


def iniciar(pedido, execucao, agora):
    anterior = consultar(pedido, execucao)
    if anterior:
        return anterior
    inicio = dict(
        id=f"{pedido['id']}:{execucao['revisao']}", chave=execucao["chave"], destinatario="simulado", quando=agora()
    )
    pedido.setdefault("inicios_simulados", []).append(inicio)
    return inicio


def entregar(pedido, execucao, a, ambiente):
    salvar, agora = ambiente
    if execucao["estado"] == "incerto":
        if a.queda == "consulta":
            return
        inicio = consultar(pedido, execucao)
        execucao.setdefault("consultas", []).append(dict(quando=agora(), encontrado=bool(inicio)))
        if inicio:
            execucao.update(estado="iniciado", inicio=inicio)
            return
        execucao["estado"] = "reservado"
    if a.passo == "conferir" or execucao["estado"] != "reservado":
        return
    execucao["estado"] = "incerto"
    salvar()
    if a.queda == "antes":
        return
    inicio = iniciar(pedido, execucao, agora)
    salvar()
    if a.queda != "depois":
        execucao.update(estado="iniciado", inicio=inicio)


def simular(pedido, a, salvar, agora):
    execucao = next((e for e in pedido.get("execucoes", []) if e["revisao"] == a.revisao), None)
    if not execucao:
        if a.passo != "reservar":
            raise ValueError("não há reserva para esta revisão")
        execucao = reservar(pedido, a, agora)
    elif execucao.get("interrompida") and a.passo != "conferir":
        raise ValueError("revisão interrompida; só é possível conferir")
    elif a.passo == "aceitar":
        if execucao["estado"] != "iniciado" or not (a.prova or "").strip():
            raise ValueError("aceite exige início confirmado e --prova verificada")
        aceite = dict(inicio=execucao["inicio"]["id"], prova=a.prova, quando=agora())
        execucao.update(estado="aceito", aceite=aceite)
    elif a.passo in ("conferir", "entregar"):
        entregar(pedido, execucao, a, (salvar, agora))
    salvar()
    return execucao
