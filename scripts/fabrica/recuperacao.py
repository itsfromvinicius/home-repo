from enum import Enum
from typing import NamedTuple

from scripts.fabrica import encaminhar, laco, passo, sombra


class Causa(Enum):
    AGUARDAVA_PARECER = "aguardava parecer"
    TRANSITORIA = "falha transitória"
    SEM_EVENTO = "evento ausente"
    CODIGO = "falha de código"
    INCERTA = "efeito incerto"


class Leitura(NamedTuple):
    alvo: tuple
    estado: laco.Estado
    execucoes: tuple
    head: str
    versao_corpo: str

    registro_head: str
    registro_corpo: str
    run: int
    tentativa: int
    fim: int
    clean_head: str
    aprovacao: int
    causa: Causa
    aberta: bool
    prova_ok: bool
    privacidade_ok: bool


class Decisao(NamedTuple):
    motivo: str
    repetir: bool = False


def mesmo_commit(lido):
    return (
        lido.head
        and lido.head == lido.registro_head == lido.clean_head
        and lido.versao_corpo
        and lido.versao_corpo == lido.registro_corpo
        and 0 < lido.fim < lido.aprovacao
    )


def decidir(lido):
    estado = lido.estado
    if not lido.aberta or "agent:loop" not in estado.etiquetas:
        return Decisao("fora do laço")
    if estado.preso:
        return Decisao("somente leitura")
    if estado.etiquetas & laco.OCUPADA or any(r["status"] != "completed" for r in lido.execucoes):
        return Decisao("ocupada")
    if not lido.privacidade_ok or not lido.prova_ok or estado.risco_ou_porta or estado.falta_no_registro:
        return Decisao("porta, cartão, prova ou privacidade")
    if lido.causa is not Causa.AGUARDAVA_PARECER:
        return Decisao(lido.causa.value)
    return do_registro(lido)


def do_registro(lido):
    estado = lido.estado
    if not mesmo_commit(lido) or not lido.run or not 0 < lido.tentativa < passo.TENTATIVAS_DO_REGISTRO:
        return Decisao("versão, ordem ou tentativa inválida")
    sufixo = f"/actions/runs/{lido.run}"
    if not any(r["details_url"].split("/job/")[0].endswith(sufixo) for r in estado.registros_velhos):
        return Decisao("execução divergente")
    if estado.checks.get(laco.REGISTRO) != laco.VERMELHO:
        return Decisao("sem Registro vermelho")
    if not all(estado.checks.get(nome) == laco.VERDE for nome in laco.DO_CODIGO):
        return Decisao("código não está verde")
    caso = sombra.caso_da_pr(lido.alvo[1], lido.head, estado, lido.execucoes)
    if not isinstance(caso, encaminhar.Caso) or caso.motivo != encaminhar.Motivo.REGISTRO_VELHO:
        return Decisao("sem Registro anterior ao CLEAN")
    saida = encaminhar.classificar(caso)
    return Decisao(saida.motivo, saida.acao == laco.REEXECUTAR)


def retomar(alvo, adaptador):

    inicial = adaptador.ler(alvo)
    plano = decidir(inicial)
    if not plano.repetir or inicial.alvo != alvo:
        return plano.motivo if inicial.alvo == alvo else "alvo divergente"
    with adaptador.reservar(alvo) as obteve:
        if not obteve:
            return "ocupada"
        atual = adaptador.ler(alvo)
        if atual != inicial or not decidir(atual).repetir:
            return "leitura mudou"
        if not adaptador.marcar(alvo, atual.run, atual.tentativa):
            return "aguardar confirmação"
        try:
            confirmado = adaptador.reexecutar(atual.run)
        except OSError:
            confirmado = False
        return "solicitada" if confirmado else Causa.INCERTA.value
