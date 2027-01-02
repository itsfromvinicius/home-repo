import re
from urllib.parse import unquote

from scripts.fabrica import divisao, porteiro, recibo
from scripts.fabrica.liberacao import situacao, so_falta_a_prova

PREFIXO_DA_TAREFA = re.compile(r"^#\d+ · \d+:\s*")
DESCONHECIDO = "Parou, e a Fábrica ainda não disse por quê."
PARADAS = {"agent:blocked", "needs-a-human"}
ESTADO_DA_PR = "<!-- fabrica:parada-da-pr -->"

DAS_PRS = {
    "revisão com achados": "A revisão achou problemas que ainda precisam de conserto.",
    "falta revisão": "Está esperando revisão.",
    "falta prova": "Falta registrar a prova de que funciona.",
    "Registro da PR pendente": "Falta completar o registro da entrega.",
    "liberação pendente": "Está esperando alguém liberar a continuação.",
    "verificação pendente": "Os testes automáticos ainda não terminaram.",
    "conflito": "A mudança bate com outra que já entrou.",
    "espera decisão": "Está esperando uma decisão.",
    "a execução falhou": "A tentativa de fazer falhou.",
    "revisão em curso": "A revisão está em andamento.",
    "conserto em curso": "O conserto está em andamento.",
    "pedido de revisão preso sem execução": "O pedido de revisão ficou preso.",
    "bloqueio com reserva": "Travou no meio de uma tentativa.",
}
COMECOS_DAS_PRS = {
    "teto de rodadas": "As tentativas automáticas de conserto acabaram.",
    "check vermelho: ": "Um teste automático falhou.",
    "o conserto parou": "A tentativa de conserto parou.",
    "revisão com achados": "A revisão achou problemas que ainda precisam de conserto.",
    "falha ao atualizar o ramo": "Não deu para juntar com a versão principal.",
}
COMECOS_DO_DONO = {
    "muda uma trava da Fábrica: falta o sim do dono": "Falta a sua aprovação.",
    "só falta o sim do dono": "Falta a sua aprovação.",
    "Exige pessoa: sim; falta": "Falta a sua aprovação.",
    "o registro de revisão diz Exige pessoa": "Está esperando uma decisão.",
    "as duas mudanças trazem regras opostas": "Está esperando uma decisão.",
}
DAS_CAUSAS = {
    "passageira": "Uma falha passageira interrompeu o trabalho.",
    "ramo atrasado": "Ficou para trás da versão principal.",
    "conflito com a principal": "A mudança bate com outra que já entrou.",
    "reprovado na PR": "Um teste automático reprovou a mudança.",
    "defeito da Fábrica": "A própria Fábrica teve um defeito.",
    "decisão de pessoa": "Está esperando uma decisão.",
    "teto de rodadas": "As tentativas automáticas de conserto acabaram.",
    "CLEAN sem registro ou prova": "Falta registrar a revisão ou a prova.",
    "aprovação do dono pendente": "Falta a sua aprovação.",
    "agente terminou sem commit": "A tentativa terminou sem entregar nada.",
    "tempo esgotado": "O tempo da tentativa acabou.",
    "processo morto à força": "A tentativa foi encerrada à força.",
    "trabalho não gravado": "O trabalho feito não foi guardado.",
    "execução cancelada": "A tentativa foi cancelada.",
}
CAUSAS_DO_DONO = {"decisão de pessoa", "aprovação do dono pendente"}
ANDAMENTO = {
    "agent:in-progress": "A Fábrica está trabalhando nela agora.",
    "agent:review": "A revisão está em andamento.",
    "agent:implement": "Está na vez de ser feita.",
    "agent:queued": "Está na fila da Fábrica.",
    "fabrica:espera-conserto": "Espera um conserto da Fábrica entrar.",
}
NA_FILA = {"agent:implement", "agent:queued"}


def nome_da(tarefa):
    return PREFIXO_DA_TAREFA.sub("", tarefa["title"])


def etiquetas(item):
    return {marca["name"] for marca in item.get("labels") or []}


def prs_abertas(cliente, numero):
    for evento in cliente.todas(f"issues/{numero}/timeline"):
        item = (evento.get("source") or {}).get("issue") or {}
        rota = f"pulls/{item.get('number')}"
        if (item.get("pull_request") or {}).get("url") != f"https://api.github.com/repos/{cliente.repositorio}/{rota}":
            continue
        pr = cliente.pedir("GET", rota)
        ramo = pr.get("state") == "open" and pr["head"]["ref"].startswith(f"agent/issue-{numero}-")
        if ramo and porteiro.da_fabrica(pr, cliente.repositorio):
            yield pr


def pelo_comeco(motivo, comecos):
    return next((frase for comeco, frase in comecos.items() if motivo.startswith(comeco)), None)


def explicar_pr(motivo, quem):
    if do_dono := pelo_comeco(motivo, COMECOS_DO_DONO):
        return do_dono, True
    return DAS_PRS.get(motivo) or pelo_comeco(motivo, COMECOS_DAS_PRS), quem == "dono"


def campos_de(linhas):
    return dict(linha[2:].split(": ", 1) for linha in linhas if linha.startswith("- ") and ": " in linha)


def do_estado_da_pr(comentarios, head):
    for item in comentarios:
        linhas = (item.get("body") or "").splitlines()
        if (item.get("user") or {}).get("login") != recibo.BOT or linhas[:1] != [ESTADO_DA_PR]:
            continue
        if f"`{head}`" not in "\n".join(linhas[:2]):
            return None
        campos = campos_de(linhas)
        return explicar_pr(campos.get("Motivo", ""), campos.get("Quem resolve"))
    return None


def do_recibo(comentarios, head=""):
    lidos = [(unquote(marca[1]), corpo) for marca, corpo in recibo.lidos(comentarios) if marca[0] == head]
    if not lidos:
        return None
    causa, corpo = lidos[-1]
    do_dono = causa in CAUSAS_DO_DONO or campos_de(corpo.splitlines()).get("Quem resolve") == "dono"
    return DAS_CAUSAS.get(causa), True if do_dono else None


def da_pr(cliente, pr):
    comentarios, head = cliente.todas(f"issues/{pr['number']}/comments"), pr["head"]["sha"]
    estado, tentativa = do_estado_da_pr(comentarios, head), do_recibo(comentarios, head)
    if not estado or not tentativa:
        return estado or tentativa
    chamado = bool(tentativa[1]) and "needs-a-human" in etiquetas(pr)
    return estado[0] or tentativa[0], estado[1] or chamado


def explicacao(cliente, numero, prs):
    for pr in prs:
        if achado := da_pr(cliente, pr):
            return achado
    return do_recibo(cliente.todas(f"issues/{numero}/comments"))


def parada(cliente, numero, prs, marcas):
    frase, do_dono = explicacao(cliente, numero, prs) or (None, None)
    if not frase or do_dono is None:
        do_dono = "needs-a-human" in marcas or bool(do_dono)
    return frase or DESCONHECIDO, do_dono


def entregue(cliente, tarefa):
    provas = (divisao.prova_da_pr, divisao.entregue_pela_fabrica, so_falta_a_prova)
    return any(prova(cliente, tarefa) for prova in provas)


def da_espera(cliente, numero):
    bloqueios = cliente.todas(f"issues/{numero}/dependencies/blocked_by")
    nomes = [f"“{nome_da(b)}”" for b in bloqueios if not entregue(cliente, b)]
    if not nomes:
        return None
    return "Espera a tarefa %s terminar." % " e a tarefa ".join(nomes)


def da_entrega(cliente, tarefa):
    pr, falta = situacao(cliente, dict(tarefa, repository_url=f"https://api.github.com/repos/{cliente.repositorio}"))
    if not pr:
        return None
    return "Só uma parte entrou." if falta else "Entrou, mas ainda falta a prova num caso real."


def andamento(cliente, tarefa, prs, marcas):
    numero = tarefa["number"]
    if not prs and marcas & NA_FILA and (espera := da_espera(cliente, numero)):
        return espera
    for marca, frase in ANDAMENTO.items():
        if marca in marcas:
            return frase
    if prs:
        return "Tem uma entrega aberta que ainda não entrou."
    return da_entrega(cliente, tarefa) or da_espera(cliente, numero) or "Ainda não começou."


def motivo(cliente, tarefa):
    if tarefa["state"] == "closed":
        return "Foi fechada sem a mudança entrar na versão principal.", False
    prs = list(prs_abertas(cliente, tarefa["number"]))
    marcas = etiquetas(tarefa).union(*(etiquetas(pr) for pr in prs))
    if marcas & PARADAS:
        return parada(cliente, tarefa["number"], prs, marcas)
    return andamento(cliente, tarefa, prs, marcas), False
