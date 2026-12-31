VOLTAS = 3
REVISAR, CORRIGIR, REEXECUTAR = "revisar", "corrigir", "reexecutar"
RODANDO, VERDE, VERMELHO, PARADO = "rodando", "verde", "vermelho", "parado"
LIMPO = "CLEAN"
REGISTRO = "Registro da PR"
DO_CODIGO = ("Freios", "Auditoria de dependências")
OCUPADA = {"agent:review", "agent:implement", "agent:in-progress", "agent:blocked", "needs-a-human"}


def situacao(check):
    if check["status"] != "completed":
        return RODANDO
    return {"success": VERDE, "failure": VERMELHO}.get(check["conclusion"], PARADO)


def ultimo(checks, nome):
    do_nome = [check for check in checks if check["name"] == nome]
    if not do_nome or any(situacao(check) == RODANDO for check in do_nome):
        return RODANDO
    inicio = max(check["started_at"] or "" for check in do_nome)
    ultimos = {situacao(check) for check in do_nome if (check["started_at"] or "") == inicio}
    return ultimos.pop() if len(ultimos) == 1 else PARADO


def situacoes(checks):
    return {nome: ultimo(checks, nome) for nome in (*DO_CODIGO, REGISTRO)}


def sem_revisao(revisoes, consertos):
    return revisoes >= 2 or revisoes + consertos >= VOLTAS


def sem_conserto(revisoes, consertos):
    return consertos >= 1 or revisoes >= 2
