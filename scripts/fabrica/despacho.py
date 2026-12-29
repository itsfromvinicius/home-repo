import re
from typing import NamedTuple

CONTRATO = 2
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
    tipo: str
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
    resposta = Resposta(pedido.ticket, pedido.versao, pedido.tipo, pedido.mapa)
    return pedido.tipo in ESPERAM_RESPOSTA and resposta in respostas


def referencia(valor):
    return isinstance(valor, str) and REFERENCIA.fullmatch(valor) is not None


def concluir_respondido(pedido, antes):
    if pedido.tipo == GRILL and antes is None:
        return recibo(pedido, CONCLUIDO)
    if antes is None or antes.contrato != CONTRATO or antes.estado == CONCLUIDO:
        return None
    if pedido.tipo == PROTOTYPE and (antes.estado != AGUARDANDO or not referencia(antes.artefato)):
        return None
    return antes._replace(estado=CONCLUIDO, motivo="")


def superado(pedido, fontes):
    return recibo(pedido, SUPERADO, motivo="o conteúdo mudou durante a execução", fontes=fontes)


def falhou(pedido, motivo, fontes):
    return recibo(pedido, FALHOU, motivo=motivo, fontes=fontes)


def entregar(pedido, artefato, fontes):
    if artefato != "" and not referencia(artefato):
        return falhou(pedido, "o artefato não é uma referência opaca", fontes)
    if pedido.tipo == PROTOTYPE and not artefato:
        return falhou(pedido, "o protótipo não gerou artefato", fontes)
    estado = AGUARDANDO if pedido.tipo in ESPERAM_RESPOSTA else CONCLUIDO
    return recibo(pedido, estado, fontes=fontes, artefato=artefato)


def executar(pedido, executor, versao_atual):
    fontes = ()
    try:
        if pedido.tipo == GRILL:
            consulta = executor.consultar(pedido)
            if not isinstance(consulta, (list, tuple)) or not consulta or not all(map(referencia, consulta)):
                return falhou(pedido, "fontes ausentes ou inválidas", ())
            fontes = tuple(consulta)
            if versao_atual() != pedido.versao:
                return superado(pedido, fontes)
        artefato = executor.executar(pedido, fontes)
        if versao_atual() != pedido.versao:
            return superado(pedido, fontes)
        return entregar(pedido, artefato, fontes)
    except Exception as erro:
        return falhou(pedido, f"o executor falhou: {type(erro).__name__}", fontes)


def despachar(pedido, executor, versao_atual, guardado=SEM_GUARDADO):
    motivo = recusa(pedido, versao_atual)
    if motivo:
        return recibo(pedido, RECUSADO, motivo=motivo)
    antes = anterior(pedido, guardado.recibos)
    if respondido(pedido, guardado.respostas):
        concluido = concluir_respondido(pedido, antes)
        if concluido is not None:
            return concluido
    if antes and not (antes.estado in PEDEM_TENTATIVA_NOVA and pedido.tentativa > antes.tentativa):
        return antes
    return executar(pedido, executor, versao_atual)


def libera(um, versao_atual):
    return (
        um.contrato == CONTRATO
        and um.estado == CONCLUIDO
        and um.versao == versao_atual
        and (um.tipo != PROTOTYPE or referencia(um.artefato))
    )
