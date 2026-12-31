from typing import NamedTuple

from scripts.fabrica.entrega import conferir_texto, exigir_sem_segredo
from scripts.fabrica.paradas import do_robo
from scripts.fabrica.passo_do_mapa import versao_de


class Decisao(NamedTuple):
    ticket: str
    versao: str
    intencao: str | None
    limite: str | None
    prova: str | None


def versao(pedido):
    return versao_de(f"{pedido['title']}\n{pedido['body'] or ''}")


def registrar(cliente, numero, recibo, resposta):
    if (recibo.contrato, recibo.mapa, recibo.ticket, recibo.tipo) != (2, "", str(numero), "grill-with-docs"):
        return "recusada"
    if recibo.estado == "aguardando":
        return "aguardando"
    if recibo.estado != "concluido":
        return "recusada"
    if resposta is None:
        return "aguardando"
    if (resposta.ticket, resposta.versao) != (str(numero), recibo.versao):
        return "recusada"
    if not all(
        isinstance(texto, str) and texto.strip() for texto in (resposta.intencao, resposta.limite, resposta.prova)
    ):
        return "aguardando"
    for texto in (resposta.intencao, resposta.limite, resposta.prova):
        exigir_sem_segredo("entrevista", texto)
        conferir_texto(texto)
    return _publicar(cliente, numero, resposta)


def _publicar(cliente, numero, decisao):
    rota = f"issues/{numero}/comments"
    comentarios = cliente.todas(rota)
    pedido = cliente.pedir("GET", f"issues/{numero}")
    if versao(pedido) != decisao.versao:
        return "recusada"
    marca = f"<!-- entrevista:{numero}:{decisao.versao} -->"
    texto = (
        f"{marca}\n## Decisão da entrevista\n\nIntenção: {decisao.intencao}\n\n"
        f"Limite: {decisao.limite}\n\nProva esperada: {decisao.prova}"
    )
    anterior = do_robo(comentarios, marca)
    if anterior:
        return "registrada" if anterior["body"].rstrip() == texto.rstrip() else "divergente"
    cliente.pedir("POST", rota, {"body": texto})
    return "registrada"
