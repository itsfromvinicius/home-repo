import os
import re

from scripts.fabrica import diagnostico as d
from scripts.fabrica import entrada, laco, recibo, travas

COMENTA, LIGADA = "comenta", "ligada"
CONSERTO = "agent:implement"


def reprovado_no_codigo(cliente, head):
    checks = laco.checks(cliente, head)
    estados = laco.situacoes(checks)
    if laco.RODANDO in [estados[nome] for nome in laco.DO_CODIGO]:
        return None
    for nome in laco.DO_CODIGO:
        if estados[nome] == laco.VERMELHO:
            ultimo = max((c for c in checks if c["name"] == nome), key=lambda c: c["started_at"] or "")
            execucao = re.search(r"/actions/runs/(\d+)", ultimo["details_url"] or "")
            achado = execucao and d.diagnosticar(d.ler(int(execucao[1])))
            if achado and achado.causa == d.REPROVADO:
                return achado
    return None


def pedido(cliente, pr, dados, decidido):
    modo = os.environ.get("FABRICA_DESTRAVA")
    if modo not in (COMENTA, LIGADA) or decidido not in ("mesclar", "agent:review"):
        return decidido
    achado = reprovado_no_codigo(cliente, dados["head"])
    if not achado or d.espera_pessoa(dados) or travas.sem_robo(cliente, pr, dados):
        return decidido
    if entrada.teto_da_pr(cliente, pr, CONSERTO, ""):
        return decidido
    if modo == LIGADA:
        return CONSERTO
    texto = f"Eu pediria {CONSERTO}, porque o check de código reprovou: `{achado.chave}`."
    recibo.ensaiar(cliente, pr["number"], f"vermelho-{dados['head']}", texto)
    return decidido
