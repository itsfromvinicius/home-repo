import logging
import os
import re
import subprocess

from scripts.fabrica import diagnostico as d
from scripts.fabrica import entrada, laco, recibo, rigor, travas
from scripts.fabrica import repo_de_trabalho as rt

CONSERTO = "agent:implement"


def achado_da_execucao(numero):
    try:
        with rt.no_trabalho():
            return d.diagnosticar(d.ler(numero))
    except (OSError, ValueError, subprocess.SubprocessError) as erro:
        logging.warning("não consegui ler a execução %s (%s): causa não identificada", numero, type(erro).__name__)
        return None


def reprovado_no_codigo(cliente, head):
    checks = laco.checks(cliente, head)
    estados = laco.situacoes(checks)
    if laco.RODANDO in [estados[nome] for nome in laco.DO_CODIGO]:
        return None
    for nome in laco.DO_CODIGO:
        if laco.VERMELHO in (estados[nome],):
            ultimo = max((c for c in checks if c["name"] == nome), key=lambda c: c["started_at"] or "")
            execucao = re.search(r"/actions/runs/(\d+)", ultimo["details_url"] or "")
            achado = execucao and achado_da_execucao(int(execucao[1]))
            if achado and achado.causa == d.REPROVADO:
                return achado
    return None


def sim_que_fica_para_a_mescla(dados, decidido):
    pessoa = rigor.pede_pessoa(dados["registros"], dados["head"], dados["arquivos"])
    return pessoa if travas.so_falta_o_sim(decidido, pessoa) else None


def pedido(cliente, pr, dados, decidido):
    da_juncao = decidido not in ("agent:implement", "agent:blocked") and rigor.limpo_da_juncao(dados)
    sim = sim_que_fica_para_a_mescla(dados, decidido) if da_juncao else None
    if decidido not in ("mesclar", "agent:review") and not sim:
        return decidido
    modo = "ligada" if da_juncao else os.environ.get("FABRICA_DESTRAVA")
    if modo not in recibo.AGE:
        return decidido
    achado = reprovado_no_codigo(cliente, dados["head"])
    if not achado or d.espera_pessoa(dados) not in (None, sim) or travas.sem_robo(cliente, pr, dados):
        return decidido
    if entrada.teto_da_pr(cliente, pr, CONSERTO, ""):
        return decidido
    if recibo.AGE[modo]:
        return CONSERTO
    texto = f"Eu pediria {CONSERTO}, porque o check de código reprovou: `{achado.chave}`."
    recibo.ensaiar(cliente, pr["number"], f"vermelho-{dados['head']}", texto)
    return decidido
