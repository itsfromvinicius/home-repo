from typing import NamedTuple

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
    if (
        recibo.get("contrato"),
        recibo.get("mapa"),
        recibo.get("ticket"),
        recibo.get("tipo"),
    ) != (2, "", str(numero), "grill-with-docs"):
        return "recusada"
    if recibo.get("estado") == "aguardando":
        return "aguardando"
    if recibo.get("estado") != "concluido":
        return "recusada"
    if resposta is None:
        return "aguardando"
    if (resposta.ticket, resposta.versao) != (str(numero), recibo.get("versao")):
        return "recusada"
    if not all(
        isinstance(texto, str) and texto.strip() for texto in (resposta.intencao, resposta.limite, resposta.prova)
    ):
        return "aguardando"
    return _publicar(cliente, numero, resposta)


def _publicar(cliente, numero, decisao):
    rota = f"issues/{numero}/comments"
    comentarios = cliente.todas(rota)
    pedido = cliente.pedir("GET", f"issues/{numero}")
    if versao(pedido) != decisao.versao:
        return "recusada"
    marca = f"<!-- entrevista:{numero}:{decisao.versao} -->"
    for item in comentarios:
        if item["user"]["login"] == "github-actions[bot]" and item["body"].partition("\n")[0] == marca:
            return "registrada"
    texto = (
        f"{marca}\n## Decisão da entrevista\n\nIntenção: {decisao.intencao}\n\n"
        f"Limite: {decisao.limite}\n\nProva esperada: {decisao.prova}"
    )
    cliente.pedir("POST", rota, {"body": texto})
    return "registrada"
