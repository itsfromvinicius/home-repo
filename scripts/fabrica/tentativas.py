from typing import NamedTuple

from scripts.fabrica import diagnostico as d

POR_COMMIT = 1
POR_PR = {d.PASSAGEIRA: 3, d.RAMO_ATRASADO: 1, d.CONFLITO: 2, d.REPROVADO: 2}


class Tentativa(NamedTuple):
    pr: str
    head: str
    achado: d.Diagnostico


def esgotada(nova, historico):
    antes = [t for t in historico if t.pr == nova.pr]
    if antes and antes[-1].achado.chave == nova.achado.chave:
        return True
    feitas = [t for t in antes if t.achado.causa == nova.achado.causa and not t.achado.travada]
    no_commit = sum(t.head == nova.head for t in feitas)
    return no_commit >= POR_COMMIT or len(feitas) >= POR_PR[nova.achado.causa]


def com_limite(nova, historico):
    if nova.achado.causa in POR_PR and esgotada(nova, historico):
        return nova._replace(achado=nova.achado._replace(travada=True))
    return nova
