import logging
import os
import subprocess
import sys

from scripts.fabrica import fluxo_das_etapas
from scripts.fabrica import historico_paradas as historico
from scripts.fabrica import repo_de_trabalho as rt

ATIVA = "agent:in-progress"
BLOQUEIO = "agent:blocked"
PESSOA = "needs-a-human"
ATUALIZAR = "agent:update-branch"
ESPERA_CONSERTO = "fabrica:espera-conserto"
DE_CONFLITO = {ATUALIZAR, "agent:conflito"}
TABELA = fluxo_das_etapas.TABELA
CATALOGO = fluxo_das_etapas.CATALOGO
ETAPAS = set(CATALOGO)
FLUXO = fluxo_das_etapas.FLUXO
FLUXOS_ANTIGOS = tuple(fluxo_das_etapas.ANTIGOS)
PEDIDOS = ETAPAS | {etapa + "-queued" for etapa in ETAPAS}
ESTADOS = PEDIDOS | {ATIVA, BLOQUEIO, PESSOA, "agent:queued", "agent:implement", "agent:review"}
ABERTOS = ESTADOS | {ESPERA_CONSERTO}


def etapa_do_tipo(marcas):
    tipos = {m for m in marcas if m.startswith("wayfinder:")}
    if not tipos:
        return None
    etapa = "agent:" + tipos.pop().removeprefix("wayfinder:")
    if not tipos and etapa == "agent:grilling":
        return "entrevista com o dono, fora da Fábrica"
    if tipos or etapa not in ETAPAS:
        return "confira o tipo wayfinder: do ticket"
    return etapa


def conferir_tipo(marcas, saida, etapa):
    if "wayfinder:prototype" in marcas and saida.startswith(":") and saida != ":step:":
        raise SystemExit("protótipo não autoriza outra entrega, fechamento ou implementação")
    tipo = etapa_do_tipo(marcas)
    if tipo and etapa is not None and tipo != etapa:
        raise SystemExit("o tipo do ticket mudou")


def trocar(atuais, novo, escrever, *, conflito=False):
    anteriores = (ABERTOS | DE_CONFLITO) & atuais
    if novo not in ESTADOS | {ATUALIZAR}:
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


def reservar_conflito(gh, pr, espera_sim=False):
    atuais = {item["name"] for item in pr["labels"]}
    escrever = editar(gh, "pr", pr["number"])
    final = trocar(atuais - ({PESSOA} if espera_sim else set()), ATIVA, escrever, conflito=True)
    if espera_sim:
        escrever(False, PESSOA)
    if (BLOQUEIO in atuais or espera_sim) and final not in historico.PARADAS:
        registrar(gh, pr["number"], "Liberação", historico.do_conflito(BLOQUEIO in atuais))


def pedir_atualizacao(gh, pr):
    atuais = {item["name"] for item in pr["labels"]}
    trocar(atuais - {PESSOA}, ATUALIZAR, editar(gh, "pr", pr["number"]), conflito=True)
    if BLOQUEIO in atuais:
        registrar(gh, pr["number"], "Liberação", historico.do_conflito(True))


def por_api(pedir, numero):
    rota = f"issues/{numero}/labels"

    def escrever(adicionar, nome):
        if adicionar:
            pedir("POST", rota, {"labels": [nome]})
        else:
            pedir("DELETE", f"{rota}/{nome}")

    return escrever


def via_api(pedir, numero, atuais, novo):
    return trocar(atuais, novo, por_api(pedir, numero))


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


def main(tipo, numero, novo, *retirar):
    if tipo == "pr" and novo == "falhou":
        return finalizar(numero, *retirar)
    if tipo == "pr" and novo == ATIVA:
        armado = gh("pr", "view", numero, "--json", "autoMergeRequest", "--jq", ".autoMergeRequest != null")
        if armado.strip() == "true":
            gh("pr", "merge", numero, "--disable-auto")
    atuais = ler(gh, tipo, numero)
    if novo == "retirar":
        escrever = editar(gh, tipo, numero)
        for nome in retirar:
            if nome in atuais and nome in ESTADOS - {PESSOA, BLOQUEIO}:
                escrever(False, nome)
        return
    final = aplicar(tipo, numero, atuais, novo)
    if novo != final and novo not in {PESSOA, BLOQUEIO}:
        raise SystemExit(f"parada mantida: {final}")


if __name__ == "__main__":
    rt.entrar(os.environ)
    main(*sys.argv[1:])
