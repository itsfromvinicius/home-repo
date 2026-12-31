import json
import logging
import re
import subprocess
import sys
from pathlib import Path

from scripts.fabrica import historico_paradas as historico

ATIVA = "agent:in-progress"
BLOQUEIO = "agent:blocked"
PESSOA = "needs-a-human"
MARCA_DE_RODADA = re.compile(
    r"<!-- entrevista (grilling|wayfinder) ([1-9]\d*) (grilling|destino|largura|final|claro) -->\n"
)
ENTREVISTAS = {"agent:grilling", "agent:wayfinder"}
TABELA = Path(__file__).resolve().parents[2] / ".sandcastle/agent-workflows/etapas.json"
CATALOGO = json.loads(TABELA.read_text(encoding="utf-8"))
ETAPAS = set(CATALOGO)
FLUXOS = tuple(nome.replace(":", "-") + ".yml" for nome in CATALOGO)
PEDIDOS = ETAPAS | {etapa + "-queued" for etapa in ETAPAS}
ESTADOS = PEDIDOS | {ATIVA, BLOQUEIO, PESSOA, "agent:queued", "agent:implement", "agent:review"}


def etapa_do_tipo(marcas):
    tipos = {m for m in marcas if m.startswith("wayfinder:")}
    if not tipos:
        return None
    etapa = "agent:" + tipos.pop().removeprefix("wayfinder:")
    if tipos or (etapa not in ETAPAS and etapa != "agent:grilling"):
        return "confira o tipo wayfinder: do ticket"
    return etapa


def trocar(atuais, novo, escrever, *, conflito=False):
    anteriores = ESTADOS & atuais
    if novo not in ESTADOS:
        raise ValueError(novo)
    if PESSOA in anteriores:
        novo = PESSOA
    elif BLOQUEIO in anteriores and not conflito:
        novo = BLOQUEIO
    if novo not in anteriores:
        escrever(True, novo)
    for nome in sorted(anteriores - {novo}):
        escrever(False, nome)
    return novo


def editar(gh, tipo, numero):
    def escrever(adicionar, nome):
        if adicionar:
            gh(tipo, "edit", str(numero), "--add-label", nome)
            return
        comando = (tipo, "edit", str(numero), "--remove-label", nome)
        try:
            gh(*comando)
        except subprocess.CalledProcessError:
            if nome != ATIVA:
                raise
            if nome in ler(gh, tipo, str(numero)):
                gh(*comando)

    return escrever


def registrar(gh, numero, acao, motivo):
    try:
        gh("pr", "comment", str(numero), "--body", historico.da_fabrica(acao, motivo))
    except (subprocess.CalledProcessError, SystemExit, OSError) as erro:
        logging.warning("Não gravei %s na PR #%s: %s", acao, numero, erro)


def na_pr(gh, pr, novo, *, motivo="a execução falhou"):
    atuais = {item["name"] for item in pr["labels"]}
    final = trocar(atuais, novo, editar(gh, "pr", pr["number"]))
    if entrou_em_parada(atuais, final):
        registrar(gh, pr["number"], "Parada", motivo)
    return final


def entrou_em_parada(atuais, final):
    return final in historico.PARADAS and atuais.isdisjoint(historico.PARADAS)


def reservar_conflito(gh, pr):
    atuais = {item["name"] for item in pr["labels"]}
    final = trocar(atuais, ATIVA, editar(gh, "pr", pr["number"]), conflito=True)
    if BLOQUEIO in atuais and final not in historico.PARADAS:
        registrar(gh, pr["number"], "Liberação", "atualizar o ramo em conflito")


def via_api(pedir, numero, atuais, novo):
    rota = f"issues/{numero}/labels"

    def escrever(adicionar, nome):
        if adicionar:
            pedir("POST", rota, {"labels": [nome]})
        else:
            pedir("DELETE", f"{rota}/{nome}")

    return trocar(atuais, novo, escrever)


def gh(*args):
    return subprocess.check_output(["gh", *args], text=True)


def ler(gh, tipo, numero):
    return set(gh(tipo, "view", numero, "--json", "labels", "--jq", ".labels[].name").splitlines())


def soltar(gh, pr):
    if any(item["name"] == ATIVA for item in pr["labels"]):
        editar(gh, "pr", pr["number"])(False, ATIVA)


def finalizar(numero, head):
    atuais = ler(gh, "pr", numero)
    if ATIVA not in atuais:
        return
    if head and gh("pr", "view", numero, "--json", "headRefOid", "--jq", ".headRefOid").strip() != head:
        editar(gh, "pr", numero)(False, ATIVA)
    else:
        aplicar("pr", numero, atuais, BLOQUEIO)


def aplicar(tipo, numero, atuais, novo):
    final = trocar(atuais, novo, editar(gh, tipo, numero))
    if tipo == "pr" and entrou_em_parada(atuais, final):
        motivo = {BLOQUEIO: "a execução falhou", PESSOA: "espera decisão"}[final]
        registrar(gh, numero, "Parada", motivo)
    return final


def ajustar(escrever, atuais, acao, nomes):
    if acao == "entrevistar":
        [nome] = ENTREVISTAS.intersection(nomes)
        escrever(True, nome)
        return
    for nome in nomes:
        if nome in atuais and nome in ESTADOS - {PESSOA, BLOQUEIO}:
            escrever(False, nome)


def main(tipo, numero, novo, *retirar):
    if tipo == "pr" and novo == "falhou":
        return finalizar(numero, *retirar)
    if tipo == "pr" and novo == ATIVA:
        armado = gh("pr", "view", numero, "--json", "autoMergeRequest", "--jq", ".autoMergeRequest != null")
        if armado.strip() == "true":
            gh("pr", "merge", numero, "--disable-auto")
    atuais = ler(gh, tipo, numero)
    if novo in ("retirar", "entrevistar"):
        return ajustar(editar(gh, tipo, numero), atuais, novo, retirar)
    final = aplicar(tipo, numero, atuais, novo)
    if novo != final and novo not in {PESSOA, BLOQUEIO}:
        raise SystemExit(f"parada mantida: {final}")


if __name__ == "__main__":
    main(*sys.argv[1:])
