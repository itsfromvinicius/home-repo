import json
import re
import sqlite3
from contextlib import closing
from typing import NamedTuple

from scripts.fabrica import cota_etapa, entrada, estado, fila

POSSE = "agent:repasse"
GRUPO = "fabrica-reserva-etapa"


class Reserva(NamedTuple):
    repo: str
    numero: int
    etapa: str
    recibo: int
    sha: str
    versao: str
    fase: str


def diario(banco, repo):
    linhas = banco.execute("SELECT dados FROM repasse WHERE repo = ? ORDER BY numero", (repo,))
    return [Reserva(**json.loads(dados)) for (dados,) in linhas]


def registrar(banco, reserva):
    with banco:
        banco.execute(
            "INSERT OR REPLACE INTO repasse (repo, numero, dados) VALUES (?, ?, ?)",
            (reserva.repo, reserva.numero, json.dumps(reserva._asdict())),
        )


def execucao_viva(github):
    for fluxo in (*entrada.FLUXOS, "agent-update-branch.yml"):
        pagina = 1
        while True:
            rota = f"actions/workflows/{fluxo}/runs?per_page=100&page={pagina}"
            lote = github.pedir("GET", rota)["workflow_runs"]
            if any(r["status"] != "completed" for r in lote):
                return True
            if len(lote) < 100:
                break
            pagina += 1
    return False


def ultimo_recibo(github, numero, etapa):
    for comentario in reversed(github.todas(f"issues/{numero}/comments")):
        if comentario["user"]["id"] != github.autor or entrada.AVISO not in comentario["body"]:
            continue
        if cota_etapa.recibo([comentario], github.autor, etapa):
            return comentario["id"]
        return None
    return None


def conferir(github, item, etapa):
    numero = item["number"]
    if item["state"] != "open" or "pull_request" in item or cota_etapa.SONDA in fila.etiquetas(item):
        return None
    pedido = github.ler_issue(numero)
    if not pedido or not github.livre(numero) or github.entregue(numero):
        return None
    recibo = ultimo_recibo(github, numero, etapa)
    sha = github.ponta()
    if not recibo or not isinstance(sha, str) or not re.fullmatch("[0-9a-f]{40}", sha):
        return None
    return Reserva(github.repositorio, numero, etapa, recibo, sha, entrada.versao(pedido), "intencao")


def buscar(github, ocupadas):
    numeros = {n for etapa in estado.ETAPAS for n in github.issues_com(etapa + "-queued")}
    for numero in sorted(numeros - ocupadas):
        for _, _, _, _, rota, item in cota_etapa.aguardando(github, [numero], github.autor):
            if POSSE not in fila.etiquetas(item) and (reserva := conferir(github, item, rota)):
                return reserva
    return None


def assumir(github, banco, reserva):
    rota = f"issues/{reserva.numero}"
    item = github.pedir("GET", rota)
    if conferir(github, item, reserva.etapa) != reserva:
        registrar(banco, reserva._replace(fase="reconciliar"))
        return None
    marcas = fila.etiquetas(item)
    espera = reserva.etapa + "-queued"
    atuais = marcas & estado.ESTADOS
    if atuais == {espera} and POSSE not in marcas:
        github.pedir("POST", rota + "/labels", {"labels": [POSSE, estado.ATIVA]})
    elif POSSE not in marcas or atuais not in ({estado.ATIVA, espera}, {estado.ATIVA}):
        registrar(banco, reserva._replace(fase="reconciliar"))
        return None
    if espera in atuais:
        github.pedir("DELETE", rota + "/labels/" + espera)
    atual = github.pedir("GET", rota)
    final = fila.etiquetas(atual) & (estado.ESTADOS | {POSSE})
    if final != {POSSE, estado.ATIVA} or conferir(github, atual, reserva.etapa) != reserva:
        registrar(banco, reserva._replace(fase="reconciliar"))
        return None
    pronta = reserva._replace(fase="reservada")
    registrar(banco, pronta)
    return pronta


def ciclo(github, arquivo, *, ligado=False):
    if ligado is not True:
        return None
    with github.reserva_etapa(GRUPO), closing(sqlite3.connect(arquivo)) as banco:
        banco.execute(
            "CREATE TABLE IF NOT EXISTS repasse (repo TEXT, numero INTEGER, dados TEXT, PRIMARY KEY(repo, numero))"
        )
        if execucao_viva(github):
            return None
        anteriores = diario(banco, github.repositorio)
        for reserva in anteriores:
            if reserva.fase == "intencao":
                return assumir(github, banco, reserva)
        nova = buscar(github, {r.numero for r in anteriores})
        if nova:
            registrar(banco, nova)
            return assumir(github, banco, nova)
    return None
