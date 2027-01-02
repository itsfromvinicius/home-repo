import os
import re
import sys
from typing import NamedTuple
from urllib.parse import quote, unquote

from scripts.fabrica import diagnostico as d
from scripts.fabrica import paradas
from scripts.fabrica.motivo import ESPERA_DE_PR, FALTA_DECISAO
from scripts.fabrica.recibo import lidos
from scripts.freios import saida_utf8
from scripts.freios.github_api import Cliente
from scripts.freios.sim_no_pedido import ler_julgada

POR_COMMIT = 1
POR_PR = {
    d.PASSAGEIRA: 3,
    d.RAMO_ATRASADO: 1,
    d.CONFLITO: 2,
    d.REPROVADO: 2,
    d.TEMPO: 1,
    d.MORTO: 1,
    d.NAO_GRAVADO: 1,
    d.SEM_COMMIT: 1,
    d.CANCELADA: 1,
}
MESMA_CONTA = {d.MORTO: d.TEMPO}

SIM_OU_NAO = {"sim": True, "nao": False}


class Tentativa(NamedTuple):
    pr: str
    head: str
    achado: d.Diagnostico
    execucao: str = ""


def anteriores(nova, historico):
    return [t for t in historico if t.pr == nova.pr and not (t.execucao and t.execucao == nova.execucao)]


def sem_retomada(tentativa):
    return tentativa.achado.chave.startswith((ESPERA_DE_PR, FALTA_DECISAO))


def falha(tentativa):
    achado = tentativa.achado
    return d.SEM_COMMIT if achado.causa == d.SEM_COMMIT and not sem_retomada(tentativa) else achado.chave


def mesma_falha(nova, historico):
    antes = anteriores(nova, historico)
    return bool(antes) and falha(antes[-1]) == falha(nova)


def esgotada(nova, historico):
    antes = anteriores(nova, historico)
    if sem_retomada(nova):
        return any(t.achado.chave == nova.achado.chave for t in antes)
    if mesma_falha(nova, historico):
        return True
    conta = MESMA_CONTA.get(nova.achado.causa, nova.achado.causa)
    antes = [t for t in antes if not sem_retomada(t)]
    feitas = [t for t in antes if MESMA_CONTA.get(t.achado.causa, t.achado.causa) == conta and not t.achado.travada]
    no_commit = sum(t.head == nova.head for t in feitas)
    return no_commit >= POR_COMMIT or len(feitas) >= POR_PR[nova.achado.causa]


def com_limite(nova, historico):
    if nova.achado.causa in POR_PR and esgotada(nova, historico):
        return nova._replace(achado=nova.achado._replace(travada=True))
    return nova


def recibo(tentativa):
    achado = tentativa.achado
    return (
        f"<!-- fabrica:tentativa head={tentativa.head} causa={quote(achado.causa)} chave={quote(achado.chave)} "
        f"travada={'sim' if achado.travada else 'nao'} execucao={tentativa.execucao} -->"
    )


def recibos(numero, comentarios):
    achados = []
    for (head, causa, chave, travada, execucao), _ in lidos(comentarios):
        achado = d.Diagnostico(unquote(causa), unquote(chave), "", SIM_OU_NAO[travada])
        achados.append(Tentativa(numero, head, achado, execucao))
    return achados


def alvo(cliente, numero):
    item = cliente.pedir("GET", f"issues/{numero}")
    if "pull_request" in item:
        dados = ler_julgada(cliente, int(numero))
        return True, d.espera_pessoa(dados, cliente, cliente.pedir("GET", f"pulls/{numero}"))
    parada = paradas.PESSOA in {marca["name"] for marca in item["labels"]}
    return False, "a issue está com needs-a-human" if parada else None


def main(argumentos):
    lido = re.fullmatch(r"(\d+) (\d+):(\d+)", " ".join(argumentos))
    if not lido:
        raise SystemExit("uso: python -m scripts.fabrica.tentativas <PR ou issue> <execução>:<tentativa>")
    numero, execucao, vez = lido.groups()
    cliente = Cliente(os.environ)
    da_pr, pedido = alvo(cliente, numero)
    lida = d.ler(int(execucao), int(vez))
    achado = d.diagnosticar(lida)
    if pedido and achado.causa in POR_PR:
        achado = d.Diagnostico(d.DECISAO, "espera-pessoa", pedido)
    historico = recibos(numero, cliente.todas(f"issues/{numero}/comments"))
    nova = com_limite(Tentativa(numero, lida.head if da_pr else "", achado, f"{execucao}:{vez}"), historico)
    print(f"#{numero} | {nova.achado.causa} | {nova.achado.destino} | {nova.achado.chave} | {nova.achado.evidencia}")
    print(recibo(nova))


if __name__ == "__main__":
    saida_utf8.configurar()
    main(sys.argv[1:])
