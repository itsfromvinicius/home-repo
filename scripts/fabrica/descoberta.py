import json
from typing import NamedTuple

from scripts.fabrica import estado, fila, passo_do_mapa, selecao

TIPO = "wayfinder:"
IMPEDEM = estado.ABERTOS | {"needs-info", "needs-triage", "ready-for-human", "wontfix"}


class Leitura(NamedTuple):
    itens: list | None
    completa: bool = False


class Sugestao(NamedTuple):
    numero: int
    versao: str
    tentativa: int


class Retrato(NamedTuple):
    mapa: dict | None
    filhas: Leitura
    bloqueios: dict
    evidencias: dict
    pedidas: frozenset | None
    recibos: frozenset = frozenset()
    tentativas: dict = {}


class Descoberta(NamedTuple):
    elegiveis: list
    sem_consumidor: list
    retidas: list
    motivo: str | None = None


def inteira(leitura):
    return leitura is not None and leitura.completa and leitura.itens is not None


def impedimento_do_mapa(mapa, filhas):
    if mapa is None:
        return "não se leu o mapa"
    if not passo_do_mapa.autorizado(mapa):
        return "o mapa não autoriza pesquisa"
    total = (mapa.get("sub_issues_summary") or {}).get("total")
    if not inteira(filhas) or len(filhas.itens) != total:
        return "a lista de filhas do mapa está incompleta"
    return None


def impedimento_da_issue(item, mapa):
    marcas = fila.etiquetas(item)
    if len([marca for marca in marcas if marca.startswith(TIPO)]) != 1:
        return "mais de um tipo wayfinder:"
    if item.get("repository_url") != mapa["repository_url"] or item.get("parent_issue_url") != mapa["url"]:
        return "não é filha deste mapa"
    if pedidas := sorted(marcas & IMPEDEM):
        return "já pedida ou aguardando: " + ", ".join(pedidas)
    if item.get("assignees") != []:
        return "com responsável, ou ele não foi lido"
    if not all((item.get(campo) or "").strip() for campo in ("title", "body")):
        return "sem contexto: falta título ou corpo"
    return None


def impedimento_da_leitura(item, leitura):
    if not inteira(leitura):
        return "leitura dos bloqueios incompleta"
    if selecao.ilegivel(leitura.itens):
        return "não se leu os bloqueios"
    resumo = item.get("issue_dependencies_summary") or {}
    abertos = sum(um["state"] == "open" for um in leitura.itens)
    if (resumo.get("total_blocked_by"), resumo.get("blocked_by")) != (len(leitura.itens), abertos):
        return "as dependências lidas contradizem o mapa"
    return None


def impedimento_das_dependencias(item, bloqueios):
    numero = item["number"]
    if motivo := impedimento_da_leitura(item, bloqueios.get(numero)):
        return motivo
    grafo = {n: leitura.itens for n, leitura in bloqueios.items() if inteira(leitura)}
    pedido = fila.Pedido(numero, item["created_at"], fila.etiquetas(item))
    retidas = selecao.selecionar([pedido], grafo, True, {numero}).retidas
    return retidas[0].saida.motivo if retidas else None


def sugestao(item, retrato):
    numero = item["number"]
    conteudo = [item["title"], item["body"], retrato.evidencias[numero]]
    versao = passo_do_mapa.versao_de(json.dumps(conteudo, ensure_ascii=False))
    pedida, tentativa = retrato.tentativas.get(numero, (None, 1))
    return Sugestao(numero, versao, tentativa if pedida == versao else 1)


def repetida(item, nova, retrato):
    anteriores = [um for um in retrato.recibos if um.numero == nova.numero]
    feitas = max((um.tentativa for um in anteriores if um.versao == nova.versao), default=0)
    reaberta = item.get("state_reason") == "reopened"
    sem_recibo = not anteriores and nova.tentativa == 1
    if reaberta and (feitas >= nova.tentativa or sem_recibo):
        return "reaberta sem mudança conhecida: só com nova tentativa explícita"
    if nova.numero in retrato.pedidas and sem_recibo:
        return "já pedida ou entregue sem recibo: só com nova tentativa explícita"
    return "versão já pesquisada" if feitas >= nova.tentativa else None


def avaliar(item, retrato):
    motivo = impedimento_da_issue(item, retrato.mapa)
    if not motivo and not retrato.evidencias.get(item["number"]):
        motivo = "não se leu a revisão da evidência"
    motivo = motivo or impedimento_das_dependencias(item, retrato.bloqueios)
    if motivo:
        return None, motivo
    nova = sugestao(item, retrato)
    return nova, repetida(item, nova, retrato)


def pesquisas(filhas):
    abertas = {
        item["number"]: item
        for item in filhas
        if item["state"] == "open" and passo_do_mapa.PESQUISA in fila.etiquetas(item)
    }
    return sorted(abertas.values(), key=lambda item: (item["created_at"], item["number"]))


def descobrir(retrato, consumidor):
    if motivo := impedimento_do_mapa(retrato.mapa, retrato.filhas):
        return Descoberta([], [], [], motivo)
    if retrato.pedidas is None:
        return Descoberta([], [], [], "não se leram os pedidos anteriores")
    livres, retidas = [], []
    for item in pesquisas(retrato.filhas.itens):
        nova, motivo = avaliar(item, retrato)
        if motivo:
            retidas.append((item["number"], motivo))
        else:
            livres.append(nova)
    return Descoberta(livres if consumidor else [], [] if consumidor else livres, retidas)
