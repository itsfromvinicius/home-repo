import re
from typing import NamedTuple

CONTRATO = 1
RESEARCH, PROTOTYPE, GRILL, TASK = "research", "prototype", "grill-with-docs", "task"
TIPOS = (RESEARCH, PROTOTYPE, GRILL, TASK)
ESPERAM_RESPOSTA = (PROTOTYPE, GRILL)
CONCLUIDO, AGUARDANDO, FALHOU, SUPERADO, RECUSADO = "concluido", "aguardando", "falhou", "superado", "recusado"
PEDEM_TENTATIVA_NOVA = (FALHOU, SUPERADO)
REFERENCIA = re.compile(r"[A-Za-z0-9_-]{1,64}")


class Pedido(NamedTuple):
    ticket: str
    tipo: str
    versao: str
    mapa: str = ""
    autorizado: bool = False
    liberado: bool = False
    tentativa: int = 1


class Resposta(NamedTuple):
    ticket: str
    versao: str
    mapa: str = ""


class Recibo(NamedTuple):
    contrato: int
    mapa: str
    ticket: str
    tipo: str
    versao: str
    tentativa: int
    estado: str
    motivo: str = ""
    fontes: tuple = ()
    artefato: str = ""


class Guardado(NamedTuple):
    recibos: tuple = ()
    respostas: tuple = ()


SEM_GUARDADO = Guardado()


def recibo(pedido, estado, **detalhes):
    return Recibo(
        CONTRATO, pedido.mapa, pedido.ticket, pedido.tipo, pedido.versao, pedido.tentativa, estado, **detalhes
    )


def recusa(pedido, versao_atual):
    if pedido.tipo not in TIPOS:
        return "tipo desconhecido"
    if not pedido.versao or pedido.versao != versao_atual():
        return "versão antiga"
    if not pedido.autorizado:
        return "sem permissão"
    if not pedido.liberado:
        return "não liberado"
    return ""


def anterior(pedido, recibos):
    chave = (pedido.mapa, pedido.ticket, pedido.tipo, pedido.versao)
    mesmos = [um for um in recibos if (um.mapa, um.ticket, um.tipo, um.versao) == chave and um.estado != RECUSADO]
    for estado in (CONCLUIDO, AGUARDANDO):
        for um in mesmos:
            if um.estado == estado:
                return um
    return max(mesmos, key=lambda um: um.tentativa, default=None)


def respondido(pedido, respostas):
    return pedido.tipo in ESPERAM_RESPOSTA and Resposta(pedido.ticket, pedido.versao, pedido.mapa) in respostas


def concluir_respondido(pedido, antes):
    if antes is None:
        return recibo(pedido, CONCLUIDO)
    if antes.estado == CONCLUIDO:
        return antes
    return recibo(pedido, CONCLUIDO, fontes=antes.fontes, artefato=antes.artefato)


def superado(pedido, fontes):
    return recibo(pedido, SUPERADO, motivo="o conteúdo mudou durante a execução", fontes=fontes)


def falhou(pedido, motivo, fontes):
    return recibo(pedido, FALHOU, motivo=motivo, fontes=fontes)


def entregar(pedido, artefato, fontes):
    if artefato and not REFERENCIA.fullmatch(artefato):
        return falhou(pedido, "o artefato não é uma referência opaca", fontes)
    if pedido.tipo == PROTOTYPE and not artefato:
        return falhou(pedido, "o protótipo não gerou artefato", fontes)
    estado = AGUARDANDO if pedido.tipo in ESPERAM_RESPOSTA else CONCLUIDO
    return recibo(pedido, estado, fontes=fontes, artefato=artefato)


def executar(pedido, executor, versao_atual):
    fontes = ()
    try:
        if pedido.tipo == GRILL:
            fontes = tuple(executor.consultar(pedido))
            if not fontes:
                return falhou(pedido, "nenhuma fonte consultada antes de perguntar", fontes)
            if versao_atual() != pedido.versao:
                return superado(pedido, fontes)
        artefato = executor.executar(pedido, fontes)
    except Exception as erro:
        return falhou(pedido, f"o executor falhou: {type(erro).__name__}", fontes)
    if versao_atual() != pedido.versao:
        return superado(pedido, fontes)
    return entregar(pedido, artefato, fontes)


def despachar(pedido, executor, versao_atual, guardado=SEM_GUARDADO):
    motivo = recusa(pedido, versao_atual)
    if motivo:
        return recibo(pedido, RECUSADO, motivo=motivo)
    antes = anterior(pedido, guardado.recibos)
    if respondido(pedido, guardado.respostas):
        return concluir_respondido(pedido, antes)
    if antes and not (antes.estado in PEDEM_TENTATIVA_NOVA and pedido.tentativa > antes.tentativa):
        return antes
    return executar(pedido, executor, versao_atual)


def libera(um, versao_atual):
    return um.contrato == CONTRATO and um.estado == CONCLUIDO and um.versao == versao_atual
