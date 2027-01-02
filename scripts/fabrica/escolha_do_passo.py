import collections

from scripts.fabrica import entrada, fluxos, paradas, prova_pedida, rigor, travas
from scripts.freios.registro_da_pr import (
    Pr,
    com_veredito,
    do_head_de,
    falta_da_prova_grave,
    falta_da_prova_no_head,
    grave,
    veredito_que_reprova,
    veto,
)

Escolha = collections.namedtuple("Escolha", "tipo valor gravado", defaults=(False,))
AVISAR, PARAR, COMENTAR, PUBLICAR = "avisar", "parar", "comentar", "publicar"
SEM_TERCEIRA = "sem terceira"


def sem_prova(proposta, dados, motivo):
    if fluxos.fora_do_alcance(dados["arquivos"]) or not falta_da_prova_no_head(proposta):
        return paradas.Aviso(motivo, "chief", travas.REGISTRAR_PROVA)
    return "agent:implement"


def decidir(pr, dados, acao):
    head = dados["head"]
    registros = dados["registros"]
    todos = com_veredito(registros)
    if acao == "falha":
        return "agent:blocked"
    ruim = veredito_que_reprova(todos, head)
    if not ruim and not entrada.clean(registros, head, dados["autor"]):
        return "agent:implement" if prova_pedida.anterior(registros, head) else "agent:review"
    proposta = Pr(dados["corpo"], head, registros=registros, prova=dados.get("prova"), herdado=dados.get("herdado"))
    proposta.adia_prova = dados.get("adia_prova", False)
    proposta.sim_do_pedido = dados.get("sim_do_pedido")
    if motivo := veto(proposta, do_head_de(todos, head), pessoa=not rigor.sim_so_na_mescla(dados)):
        if motivo == travas.FALTA_A_VOLTA.motivo:
            return travas.FALTA_A_VOLTA
        return paradas.Aviso(motivo, "chief", "Confira o veto e regularize o registro deste commit.")
    if ruim:
        conflitantes = [r for r in registros if getattr(r, "commit_id", head) != head]
        if ruim != "FINDINGS" or veredito_que_reprova(com_veredito(conflitantes), head):
            return "agent:blocked"
        return "agent:implement"
    if grave(dados["arquivos"]) and (motivo := falta_da_prova_grave(proposta)):
        return sem_prova(proposta, dados, motivo)
    return "mesclar"


def motivo_do_desarme(pedido):
    if isinstance(pedido, (travas.Bloqueio, paradas.Aviso)):
        return pedido.motivo
    return None if pedido == "mesclar" else "falta uma trava neste head"


def sem_teto(decisao):
    pedido = decisao.pedido
    if isinstance(pedido, travas.Bloqueio):
        if decisao.acao == "retomar":
            return Escolha(AVISAR, pedido.motivo)
        return Escolha(PARAR, pedido.motivo, True)
    if isinstance(pedido, paradas.Aviso):
        return Escolha(COMENTAR, pedido)
    if decisao.acao == "falha":
        return Escolha(PARAR, "a execução falhou")
    if pedido == "agent:blocked":
        return Escolha(PARAR, "o veredito deste commit não vale como achado a consertar", True)
    return None


def escolher(cliente, pr, decisao, ja_reposta):
    if escolha := sem_teto(decisao):
        return escolha
    pedido = decisao.pedido
    atual = "" if decisao.segunda else None
    if pedido != "mesclar" and (motivo := entrada.teto_da_pr(cliente, pr, pedido, atual)):
        if motivo == entrada.REPETIDA:
            return Escolha(AVISAR, motivo)
        if pedido == "agent:review" and motivo != entrada.segunda.SEM_MOTIVO:
            return Escolha(SEM_TERCEIRA, motivo)
        return Escolha(PARAR, prova_pedida.desistencia(decisao.dados, motivo), True)
    if pedido == "agent:review" and ja_reposta(cliente, pr):
        return Escolha(AVISAR, "já houve tentativa de repor a revisão neste commit")
    return Escolha(PUBLICAR, pedido)
