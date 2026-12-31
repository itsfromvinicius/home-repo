import os
import re
import sys
from typing import NamedTuple
from urllib.parse import quote, unquote

from scripts.fabrica import diagnostico as d
from scripts.fabrica import paradas
from scripts.freios import saida_utf8
from scripts.freios.github_api import Cliente, ler_pr

POR_COMMIT = 1
POR_PR = {d.PASSAGEIRA: 3, d.RAMO_ATRASADO: 1, d.CONFLITO: 2, d.REPROVADO: 2, d.TEMPO: 1, d.NAO_GRAVADO: 1}


SIM_OU_NAO = {"sim": True, "nao": False}
MARCA = re.compile(
    r"<!-- fabrica:tentativa head=([0-9a-f]*) causa=(\S+) chave=(\S+) travada=(sim|nao) execucao=(\d+:\d+) -->"
)


class Tentativa(NamedTuple):
    pr: str
    head: str
    achado: d.Diagnostico
    execucao: str = ""


def esgotada(nova, historico):
    antes = [t for t in historico if t.pr == nova.pr and not (t.execucao and t.execucao == nova.execucao)]
    if antes and antes[-1].achado.chave == nova.achado.chave:
        return True
    feitas = [t for t in antes if t.achado.causa == nova.achado.causa and not t.achado.travada]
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
    for item in comentarios:
        marca = MARCA.fullmatch((item["body"] or "").partition("\n")[0])
        if marca and (item["user"] or {}).get("login") == "github-actions[bot]":
            head, causa, chave, travada, execucao = marca.groups()
            achado = d.Diagnostico(unquote(causa), unquote(chave), "", SIM_OU_NAO[travada])
            achados.append(Tentativa(numero, head, achado, execucao))
    return achados


def alvo(cliente, numero):
    item = cliente.pedir("GET", f"issues/{numero}")
    if "pull_request" in item:
        dados = ler_pr(cliente, int(numero))
        return dados["head"], d.espera_pessoa(dados)
    parada = paradas.PESSOA in {marca["name"] for marca in item["labels"]}
    return "", "a issue está com needs-a-human" if parada else None


def main(argumentos):
    lido = re.fullmatch(r"(\d+) (\d+):(\d+)", " ".join(argumentos))
    if not lido:
        raise SystemExit("uso: python -m scripts.fabrica.tentativas <PR ou issue> <execução>:<tentativa>")
    numero, execucao, vez = lido.groups()
    cliente = Cliente(os.environ)
    head, pedido = alvo(cliente, numero)
    achado = d.diagnosticar(d.ler(int(execucao), int(vez)))
    if pedido and achado.causa in POR_PR:
        achado = d.Diagnostico(d.DECISAO, "espera-pessoa", pedido)
    historico = recibos(numero, cliente.todas(f"issues/{numero}/comments"))
    nova = com_limite(Tentativa(numero, head, achado, f"{execucao}:{vez}"), historico)
    print(f"#{numero} | {nova.achado.causa} | {nova.achado.destino} | {nova.achado.chave} | {nova.achado.evidencia}")
    print(recibo(nova))


if __name__ == "__main__":
    saida_utf8.configurar()
    main(sys.argv[1:])
