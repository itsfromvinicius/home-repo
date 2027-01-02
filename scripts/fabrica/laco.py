import collections

from scripts.freios.github_api import ErroDoGitHub
from scripts.freios.registro_da_pr import Pr, com_veredito, do_head_de, veredito_que_reprova, veto
from scripts.freios.registro_texto import igual, linhas_que_valem, valores_de, valores_distintos
from scripts.freios.sim_no_pedido import SEM_VOLTA

VOLTAS = 3
REVISAR, CORRIGIR, REEXECUTAR = "revisar", "corrigir", "reexecutar"
RODANDO, VERDE, VERMELHO, PARADO = "rodando", "verde", "vermelho", "parado"
LIMPO = "CLEAN"
REGISTRO = "Registro da PR"
DO_CODIGO = ("Freios", "Auditoria de dependências")
PUBLICADAS = 2
SEM_PARECER = 3
SEM_TERCEIRA = "não há terceira revisão; prove o conserto com um teste ou leve uma pergunta ao dono"
PUBLICA = {"agent-review.yml": "Post the verdict on the pull request", "agent-implement-pr.yml": "Push the fixes"}
Rodada = collections.namedtuple("Rodada", "head publicada")
OCUPADA = {"agent:queued", "agent:review", "agent:implement", "agent:in-progress", "agent:blocked", "needs-a-human"}
OCUPADA |= {"fabrica:espera-conserto"}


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


def publicou(execucao, fluxo, ler):
    if not execucao.get("id") or execucao["conclusion"] in (None, "success"):
        return True
    try:
        dados = ler(f"actions/runs/{execucao['id']}/jobs?per_page=100")
        if dados["total_count"] != len(dados["jobs"]):
            return True
        passos = [passo for job in dados["jobs"] if job["name"] == "publish" for passo in job["steps"]]
        return any(passo["name"] == PUBLICA[fluxo] and passo["conclusion"] == "success" for passo in passos)
    except (ErroDoGitHub, KeyError, TypeError):
        return True


def deu_parecer(execucao, fluxo, ler):
    return fluxo == "agent-review.yml" and bool(execucao.get("conclusion")) and publicou(execucao, fluxo, ler)


def fora_do_teto(execucao, fluxo, ler, fora):
    return str(execucao.get("id")) in fora and not deu_parecer(execucao, fluxo, ler)


def no_commit(rodadas, pr):
    return any(rodada.head == pr["head"]["sha"] for rodada in rodadas)


def acabou(rodadas):
    publicadas = sum(rodada.publicada for rodada in rodadas)
    return publicadas >= PUBLICADAS or len(rodadas) - publicadas >= SEM_PARECER


def pergunta(dados):
    campos = [linha.texto for linha in linhas_que_valem(dados["corpo"])]
    julgado = dados.get("sim_do_pedido")
    sem_volta = julgado is None and valores_distintos(campos, "Door") == ["one-way"]
    registros, head = dados["registros"], dados["head"]
    if sem_volta:
        registros = [r for r in registros if do_head_de(com_veredito([r]), head)][-1:]
    pareceres = do_head_de(com_veredito(registros), head)
    if not veto(Pr(dados["corpo"], head, registros=registros, sim_do_pedido=julgado), pareceres):
        return None
    if julgado is not None:
        limpo = julgado and julgado != SEM_VOLTA and pareceres and not veredito_que_reprova(pareceres, head)
        return f"Decida se a mudança sem volta e de grande alcance deve prosseguir: {julgado}." if limpo else None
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


def assinatura(registros):
    lidos = (r for r in registros if not getattr(r, "herdado", False))
    return [(r, r.quando, getattr(r, "revisao_do_dono", None), getattr(r, "commit_id", "")) for r in lidos]
