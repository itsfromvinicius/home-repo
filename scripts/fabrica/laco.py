from scripts.freios.registro_da_pr import Pr, com_veredito, do_head_de, veto
from scripts.freios.registro_texto import igual, linhas_que_valem, valores_de, valores_distintos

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


def pergunta(dados):
    campos = [linha.texto for linha in linhas_que_valem(dados["corpo"])]
    sem_volta = valores_distintos(campos, "Door") == ["one-way"]
    registros, head = dados["registros"], dados["head"]
    if sem_volta:
        registros = [r for r in registros if do_head_de(com_veredito([r]), head)][-1:]
    pareceres = do_head_de(com_veredito(registros), head)
    if not veto(Pr(dados["corpo"], head, registros=registros), pareceres):
        return None
    if sem_volta:
        return "Decida se a mudança irreversível deve prosseguir."
    for parecer in pareceres:
        if all(any(igual(v, "sim") for v in valores_de(parecer, k)) for k in ("Muda o produto", "Exige pessoa")):
            return "Responda à decisão de produto indicada na revisão deste commit."
    return None


def checks(cliente, head):
    dados = cliente.pedir("GET", f"commits/{head}/check-runs?per_page=100")
    runs = dados["check_runs"]
    if dados.get("total_count", len(runs)) > len(runs):
        return []
    return runs
