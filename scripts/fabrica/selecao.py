from typing import NamedTuple

from scripts.fabrica import encaminhar, estado

MAPA = "wayfinder:"
RESOLVIDO = "completed"


class Retida(NamedTuple):
    numero: int
    saida: encaminhar.Saida


class Selecao(NamedTuple):
    liberadas: list
    retidas: list


def em_ciclo(numero, grafo):
    vistos, pendentes = set(), [numero]
    while pendentes:
        for um in grafo.get(pendentes.pop()) or ():
            seguinte = um.get("number")
            if seguinte == numero:
                return True
            if seguinte not in vistos:
                vistos.add(seguinte)
                pendentes.append(seguinte)
    return False


def ilegivel(bloqueios):
    return bloqueios is None or any(
        um.get("number") is None or um.get("state") not in ("open", "closed") for um in bloqueios
    )


def pendencia(numero, bloqueios):
    abertos = tuple(encaminhar.Dependencia(f"#{um['number']}", True) for um in bloqueios if um["state"] == "open")
    if not abertos:
        return None
    caso = encaminhar.Caso(
        caso=f"#{numero}",
        motivo=encaminhar.Motivo.DEPENDENCIA,
        versao="bloqueios",
        evidencia=tuple(um.numero for um in abertos),
        dependencias=abertos,
    )
    return encaminhar.classificar(caso)


def sem_resolucao(bloqueios):
    nomes = sorted(f"#{um['number']}" for um in bloqueios if um.get("state_reason") != RESOLVIDO)
    if not nomes:
        return None
    nomes = ", ".join(nomes)
    return encaminhar.esperar(f"{nomes} fechou sem resolução", f"concluir ou retirar o bloqueio de {nomes}")


def impedimento(pedido, grafo, prontos):
    if estado.ATIVA in pedido.etiquetas:
        return encaminhar.Saida(encaminhar.NADA, "já reservada")
    if pedido.numero not in prontos and any(marca.startswith(MAPA) for marca in pedido.etiquetas):
        return encaminhar.esperar("mapa em construção ou de estado desconhecido", "o mapa ficar pronto")
    bloqueios = grafo.get(pedido.numero)
    if ilegivel(bloqueios):
        return encaminhar.esperar("não se leu os bloqueios", "a leitura voltar")
    if em_ciclo(pedido.numero, grafo):
        return encaminhar.esperar("os bloqueios formam um ciclo", "desfazer o ciclo")
    return pendencia(pedido.numero, bloqueios) or sem_resolucao(bloqueios)


def selecionar(pedidos, grafo, cabe, prontos=frozenset()):
    selecao, vistos = Selecao([], []), set()
    for pedido in sorted(pedidos, key=lambda um: (um.chegada, um.numero)):
        if pedido.numero in vistos:
            continue
        vistos.add(pedido.numero)
        saida = impedimento(pedido, grafo, prontos)
        if not saida and not cabe:
            saida = encaminhar.esperar("o teto de execuções acabou", "caber uma execução")
        if saida:
            selecao.retidas.append(Retida(pedido.numero, saida))
        else:
            selecao.liberadas.append(pedido.numero)
    return selecao
