import re

MARCA = "<!-- achado:"
DA_CASA = ("OWNER", "MEMBER", "COLLABORATOR")
PRONTO, ESPERA, ABANDONADO = "pronto", "espera", "abandonado"


def citadas(repo, texto):
    padrao = rf"(?m)^PR: https://github\.com/{re.escape(repo)}/pull/([0-9]+)"
    return [int(numero) for numero in re.findall(padrao, texto)]


def destino(pr):
    if pr["merged"]:
        return PRONTO if pr["base"]["ref"] == pr["base"]["repo"]["default_branch"] else ESPERA
    return ESPERA if pr["state"] == "open" else ABANDONADO


def situacao(repo, corpo, ler_pr, ler_comentarios):
    originais = citadas(repo, corpo) if MARCA in corpo else []
    if not originais:
        return PRONTO, None
    vistas = {numero: destino(ler_pr(numero)) for numero in originais}
    if PRONTO not in vistas.values():
        da_casa = [um["body"] or "" for um in ler_comentarios() if um["author_association"] in DA_CASA]
        novas = [numero for texto in da_casa for numero in citadas(repo, texto) if numero not in vistas]
        vistas.update({numero: destino(ler_pr(numero)) for numero in novas})
    for estado in (PRONTO, ESPERA):
        for numero, visto in vistas.items():
            if visto == estado:
                return estado, numero
    return ABANDONADO, originais[0]


def na_fila(cliente, pedido):
    return situacao(
        cliente.repositorio,
        pedido.corpo,
        lambda numero: cliente.pedir("GET", f"pulls/{numero}"),
        lambda: cliente.todas(f"issues/{pedido.numero}/comments"),
    )


def fechar(escrita, pedido, url):
    aviso = f"A Fábrica fechou este achado: {url} saiu sem entrar, então o código dele não está na main."
    escrita.pedir("POST", f"issues/{pedido.numero}/comments", {"body": f"{aviso} <!-- factory:status -->"})
    corpo = pedido.corpo.replace(MARCA, "<!-- achado-abandonado:")
    fechada = {"state": "closed", "state_reason": "not_planned", "body": corpo}
    escrita.pedir("PATCH", f"issues/{pedido.numero}", fechada)


def descartar(cliente, escrita, pedidos):
    vivos = []
    for pedido in pedidos:
        estado, numero = na_fila(cliente, pedido)
        if estado == ABANDONADO:
            fechar(escrita, pedido, f"https://github.com/{cliente.repositorio}/pull/{numero}")
        else:
            vivos.append(pedido)
    return vivos
