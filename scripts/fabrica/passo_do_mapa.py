import hashlib
from typing import NamedTuple, Optional

from scripts.fabrica import encaminhar
from scripts.fabrica.encaminhar import NADA, Caso, Encaminhamento, Motivo, Saida

PESQUISAR, PROTOTIPAR, EXECUTAR, PERGUNTAR, ENCERRAR = "pesquisar", "prototipar", "executar", "perguntar", "encerrar"
ETAPAS = {
    "wayfinder:research": PESQUISAR,
    "wayfinder:prototype": PROTOTIPAR,
    "wayfinder:task": EXECUTAR,
    "wayfinder:grilling": PERGUNTAR,
}


class Recibo(NamedTuple):
    mapa: str
    ticket: str
    versao: str


class Ticket(NamedTuple):
    numero: str
    conteudo: str
    rotulos: tuple = ()
    etapa: Optional[str] = None
    bloqueadores: tuple = ()
    autorizado: bool = False
    travas: frozenset = frozenset()


class Mapa(NamedTuple):
    numero: str
    pronto: bool
    tickets: tuple
    liberados: frozenset = frozenset()
    recibos: tuple = ()


def versao_de(conteudo):
    return hashlib.sha256(conteudo.encode()).hexdigest()[:16]


def etapa_da_etiqueta(ticket):
    etapas = [ETAPAS.get(nome) for nome in ticket.rotulos if nome.startswith("wayfinder:")]
    return etapas[0] if len(etapas) == 1 else None


def resolvido(mapa, numero):
    return any(
        Recibo(mapa.numero, numero, versao_de(um.conteudo)) in mapa.recibos
        for um in mapa.tickets
        if um.numero == numero
    )


def do_ticket(mapa, ticket):
    versao = versao_de(ticket.conteudo)
    provas = {
        f"{um.numero}@{versao_de(um.conteudo)}"
        for um in mapa.tickets
        if um.numero in ticket.bloqueadores and resolvido(mapa, um.numero)
    }
    dependencias = tuple(encaminhar.Dependencia(n, not resolvido(mapa, n)) for n in ticket.bloqueadores)
    motivo = Motivo.ESCOLHA if etapa_da_etiqueta(ticket) == PERGUNTAR else Motivo.DEPENDENCIA
    pergunta = {"raiz": ticket.numero, "assinatura": versao} if motivo is Motivo.ESCOLHA else {}
    return Caso(
        ticket.numero,
        motivo,
        versao=versao,
        evidencia=(mapa.numero, *sorted(provas)),
        dependencias=dependencias,
        travas=ticket.travas,
        **pergunta,
    )


def liberacao(mapa, ticket, etapa):
    caso = do_ticket(mapa, ticket)
    pendentes = encaminhar.abertas(caso)
    if pendentes:
        nomes = ", ".join(pendentes)
        return encaminhar.esperar(f"depende de {nomes}", f"receber os recibos atuais de {nomes}")
    if ticket.numero not in mapa.liberados:
        return encaminhar.esperar("fora da fronteira", f"a fronteira liberar {ticket.numero}")
    if caso.travas or etapa == PERGUNTAR:
        return encaminhar.classificar(caso)
    if etapa == EXECUTAR and not ticket.autorizado:
        return Saida(NADA, "sem autorização registrada para executar")
    return Saida(etapa, f"etapa pedida e liberada no mapa {mapa.numero}")


def passo(mapa, ticket):
    etapa = etapa_da_etiqueta(ticket)
    if not mapa.pronto:
        return encaminhar.esperar("o mapa não está pronto", f"o mapa {mapa.numero} ficar pronto")
    if etapa is None:
        return Saida(NADA, "a etiqueta não diz uma única etapa")
    if ticket.etapa not in (None, etapa):
        return Saida(NADA, "a etapa pedida contradiz a etiqueta")
    if resolvido(mapa, ticket.numero):
        return Saida(ENCERRAR if etapa == PESQUISAR else NADA, "já há recibo deste conteúdo")
    if ticket.etapa is None:
        return Saida(NADA, "nenhuma etapa foi pedida")
    return liberacao(mapa, ticket, etapa)


def passos(mapa, vistas=frozenset()):
    novos = {}
    for ticket in mapa.tickets:
        saida = passo(mapa, ticket)
        if saida.tipo == NADA:
            continue
        identidade = ticket._replace(bloqueadores=()) if saida.tipo == ENCERRAR else ticket
        marca = encaminhar.chave(do_ticket(mapa, identidade), saida)
        if marca not in vistas:
            novos[marca] = Encaminhamento(saida, marca, (ticket.numero,))
    return list(novos.values())
