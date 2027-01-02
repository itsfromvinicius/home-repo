from urllib.parse import quote

from scripts.fabrica import decisao, destravar, divisao, estado, fila, liberacao, principal_quebrada, recibo
from scripts.fabrica import repo_de_trabalho as rt

ROTA = f"issues?state=open&labels={quote(estado.ESPERA_CONSERTO)}&per_page=100"


def esperar(contexto, alvo, numero, contado):
    parada, tentativa = alvo
    parou = tentativa._replace(achado=tentativa.achado._replace(travada=True))
    acao = f"Nada a fazer: quando o #{numero} entrar na main, o item volta à fila."
    decidido = decisao.Decisao("Fábrica", acao, f"o #{numero} na main.")
    texto = decisao.em_texto(f"{contado} Espera o conserto #{numero}.", decidido)
    marca = recibo.marca_do_conserto(recibo.ESPERA, numero)
    destravar.gravar(contexto, parou, f"{marca}\n{texto}", contexto.agora)
    etiqueta = {"labels": [estado.ESPERA_CONSERTO]}
    contexto.escrita.pedir("POST", f"issues/{parada.numero}/labels", etiqueta)
    retirar(contexto, parada.numero, estado.ATIVA)


def retirar(contexto, numero, etiqueta):
    contexto.escrita.pedir("DELETE", f"issues/{numero}/labels/{etiqueta}")


def retomar_andamento(contexto, numero, marcas):
    if estado.ATIVA in marcas:
        return False
    contexto.escrita.pedir("POST", f"issues/{numero}/labels", {"labels": [estado.ATIVA]})
    return True


def voltar_a_fila(contexto, parada, tentativa, numero):
    cliente = contexto.cliente
    marca = recibo.marca_do_conserto(recibo.ENTROU, numero)
    texto = f"{marca}\nO conserto #{numero} entrou na main."
    if principal_quebrada.ETIQUETA in parada.etiquetas:
        destravar.gravar(contexto, tentativa, texto, contexto.agora)
        parada = destravar.soltar_do_conserto(contexto, parada)
        fechada = {"state": "closed", "state_reason": "completed"}
        contexto.escrita.pedir("PATCH", f"issues/{parada.numero}", fechada)
        return
    solta = tentativa._replace(achado=tentativa.achado._replace(travada=False))
    execucao = rt.cliente_da_fabrica(cliente).pedir("GET", f"actions/runs/{solta.execucao.partition(':')[0]}")
    destravar.gravar(contexto, solta, f"{texto} Este item volta à fila.", contexto.agora)
    destravar.retomar(contexto, parada, solta, execucao)


def voltar_ao_diagnostico(contexto, parada, tentativa, numero):
    marca = recibo.marca_do_conserto(recibo.DESISTIU, numero)
    texto = f"{marca}\nO conserto #{numero} fechou sem entrar na main. Este item volta ao diagnóstico."
    retomar_andamento(contexto, parada.numero, parada.etiquetas)
    destravar.gravar(contexto, tentativa, texto, contexto.agora)
    destravar.soltar_do_conserto(contexto, parada)


def sem_espera_valida(contexto, numero, marcas, recibo_lido):
    comentario, tentativa = recibo_lido
    sem_recibo = retomar_andamento(contexto, numero, marcas)
    if tentativa and (sem_recibo or destravar.retomada(contexto.cliente, numero, comentario)):
        destravar.gravar(contexto, tentativa, "A espera por conserto acabou sem registro dele.", contexto.agora)
    retirar(contexto, numero, estado.ESPERA_CONSERTO)


def conferir(contexto, numero):
    cliente = contexto.cliente
    item = cliente.pedir("GET", f"issues/{numero}")
    marcas = fila.etiquetas(item)
    if item["state"] != "open" or marcas & (estado.ESTADOS - {estado.ATIVA}):
        retirar(contexto, numero, estado.ESPERA_CONSERTO)
        return
    comentario, tentativa = destravar.ultimo(numero, cliente.todas(f"issues/{numero}/comments"))
    esperado = [n for tipo, n in recibo.do_conserto([comentario] if comentario else []) if tipo == recibo.ESPERA]
    if not esperado or destravar.retomada(cliente, numero, comentario):
        sem_espera_valida(contexto, numero, marcas, (comentario, tentativa))
        return
    if estado.ATIVA in marcas:
        retirar(contexto, numero, estado.ATIVA)
    if parada := destravar.ler_parada(cliente, numero, estado.ESPERA_CONSERTO):
        seguir_o_conserto(contexto, parada, tentativa, esperado[0])


def seguir_o_conserto(contexto, parada, tentativa, numero):
    cliente = contexto.cliente
    conserto = cliente.pedir("GET", f"issues/{numero}")
    if conserto["state"] == "open":
        if not liberacao.so_falta_a_prova(cliente, conserto):
            liberacao.avisar(cliente, cliente, parada.numero, [conserto])
            return
        entrou = True
    else:
        entrou = divisao.prova_da_pr(cliente, conserto) or divisao.entregue_pela_fabrica(cliente, conserto)
    seguir = voltar_a_fila if entrou else voltar_ao_diagnostico
    seguir(contexto, parada, tentativa, numero)


def vigiar(contexto):
    avisos = []
    for item in contexto.cliente.pedir("GET", ROTA):
        try:
            conferir(contexto, item["number"])
        except destravar.NAO_LIDA as erro:
            avisos.append(f"#{item['number']} não teve o conserto conferido: {erro}")
    return avisos
