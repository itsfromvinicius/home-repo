import json
import subprocess
import time

from scripts.fabrica import check_da_porta, porta
from scripts.fabrica.comum import Recusa, gh, saida, trocar_etiqueta

BOAS = ("success", "skipped", "neutral")
REGISTRO, SUITE = "Registro da PR", "freios.yml"
DA_SUITE = ("Freios", "Auditoria de dependências", "Regras dos freios", *(f"Testes ({parte} de 4)" for parte in range(1, 5)))
EXIGIDOS = (*DA_SUITE, REGISTRO, check_da_porta.NOME)
PRONTA, CORRIGIR, PARADA = "fabrica:pronta", "fabrica:corrigir", "fabrica:parada"
PAUSA_S, ESPERA_DO_REGISTRO_S, ESPERA_DO_CI_S, VOLTAS = 20, 10 * 60, 40 * 60, 5


class Vermelha(Recusa):
    pass


def estado(ultimos, registro_a_caminho):
    ruins = {nome for nome, um in ultimos.items() if um["status"] == "completed" and um["conclusion"] not in BOAS}
    if registro_a_caminho and ruins == {REGISTRO}:
        return False
    if ruins:
        raise Vermelha("check vermelho: " + ", ".join(sorted(ruins))[:300])
    verdes = {nome for nome, um in ultimos.items() if um["conclusion"] == "success"}
    return all(um["status"] == "completed" for um in ultimos.values()) and verdes.issuperset(EXIGIDOS)


def esperar_ate(pronto, limite, oque):
    fim = time.monotonic() + limite
    while True:
        time.sleep(PAUSA_S)
        achado = pronto()
        if achado:
            return achado
        if time.monotonic() > fim:
            raise Recusa(f"passou do tempo esperando {oque}")


def esperar(ambiente):
    repo, head = ambiente["GITHUB_REPOSITORY"], ambiente["HEAD"]
    limite = time.monotonic() + ESPERA_DO_REGISTRO_S
    esperar_ate(lambda: estado(check_da_porta.ultimos(repo, head), time.monotonic() < limite), ESPERA_DO_CI_S, "os checks da PR")


def exigir_que_pode(ambiente):
    repo, head = ambiente["GITHUB_REPOSITORY"], ambiente["HEAD"]
    pr = gh(f"repos/{repo}/pulls/{ambiente['NUMERO']}")
    if pr["head"]["sha"] != head or pr["state"] != "open" or pr["base"]["ref"] != ambiente["PRINCIPAL"]:
        raise Recusa("a PR mudou depois da revisão")
    if PRONTA not in {rotulo["name"] for rotulo in pr["labels"]}:
        raise Recusa("alguém tirou a etiqueta fabrica:pronta")
    if not check_da_porta.aberta(repo, head, porta.marca_do_corpo(pr["body"])):
        raise Recusa("o check Porta não está verde para este commit e este corpo")
    if not estado(check_da_porta.ultimos(repo, head), False):
        raise Recusa("falta um check verde neste commit")
    return pr


def ponta(repo, ramo):
    return gh(f"repos/{repo}/git/ref/heads/{ramo}")["object"]["sha"]


def somar(repo, ramo, ambiente):
    titulo = f"Merge pull request #{ambiente['NUMERO']}"
    try:
        soma = gh(f"repos/{repo}/merges", "--input", "-", entrada=json.dumps({"base": ramo, "head": ambiente["HEAD"], "commit_message": titulo}))
    except subprocess.CalledProcessError as erro:
        if "409" not in (erro.stderr or ""):
            raise
        raise Vermelha("a PR tem conflito com a main de agora") from erro
    return soma["sha"]


def testar(repo, ramo, soma):
    gh(f"repos/{repo}/actions/workflows/{SUITE}/dispatches", "--input", "-", entrada=json.dumps({"ref": ramo}))

    def terminou():
        achadas = gh(f"repos/{repo}/actions/workflows/{SUITE}/runs?event=workflow_dispatch&head_sha={soma}")["workflow_runs"]
        return achadas[0] if achadas and achadas[0]["status"] == "completed" else None

    feita = esperar_ate(terminou, ESPERA_DO_CI_S, "os testes da soma")
    if feita["conclusion"] not in ("success", "failure"):
        raise Recusa(f"os testes da soma não terminaram ({feita['conclusion']}): {feita['html_url']}")
    if feita["conclusion"] == "failure":
        raise Vermelha(f"passa sozinha, mas quebra junto com a main de agora: {feita['html_url']}")


def levar_os_checks(repo, head, soma):
    da_pr = check_da_porta.ultimos(repo, head)
    for nome in (REGISTRO, check_da_porta.NOME):
        texto = f"Copiado do commit {head} da PR, que entrou nesta soma."
        check_da_porta.gravar(repo, soma, {"name": nome, "conclusion": da_pr[nome]["conclusion"], "output": {"title": texto, "summary": texto}})


def avancar(repo, principal, antes, soma):
    try:
        gh(f"repos/{repo}/git/refs/heads/{principal}", "--method", "PATCH", "--input", "-", entrada=json.dumps({"sha": soma, "force": False}))
    except subprocess.CalledProcessError as erro:
        agora = ponta(repo, principal)
        if agora == antes:
            raise Recusa(f"a proteção da {principal} recusou a soma: {(erro.stderr or '')[:300]}") from erro
        return agora == soma
    return True


def tentar(ambiente, ramo):
    repo, principal = ambiente["GITHUB_REPOSITORY"], ambiente["PRINCIPAL"]
    exigir_que_pode(ambiente)
    antes = ponta(repo, principal)
    gh(f"repos/{repo}/git/refs", "--input", "-", entrada=json.dumps({"ref": f"refs/heads/{ramo}", "sha": antes}))
    try:
        soma = somar(repo, ramo, ambiente)
        testar(repo, ramo, soma)
        exigir_que_pode(ambiente)
        levar_os_checks(repo, ambiente["HEAD"], soma)
        return soma if avancar(repo, principal, antes, soma) else None
    finally:
        gh(f"repos/{repo}/git/refs/heads/{ramo}", "--method", "DELETE")


def juntar(ambiente):
    numero = ambiente["NUMERO"]
    voltas = (tentar(ambiente, f"fila/{numero}-{ambiente['GITHUB_RUN_ID']}-{volta}") for volta in range(VOLTAS))
    soma = next((soma for soma in voltas if soma), None)
    if not soma:
        raise Recusa(f"a main não aceitou a soma em {VOLTAS} tentativas")
    saida(ambiente, commit=soma)


def sair_da_fila(ambiente, erro):
    repo, numero, head = ambiente["GITHUB_REPOSITORY"], ambiente["NUMERO"], ambiente["HEAD"]
    quebrou = isinstance(erro, Vermelha)
    motivo = str(erro) if isinstance(erro, Recusa) else f"o GitHub recusou um pedido: {(erro.stderr or '')[:300]}"
    execucao = f"https://github.com/{repo}/actions/runs/{ambiente['GITHUB_RUN_ID']}"
    texto = f"Saiu da fila de merge, no commit {head}: {motivo}.\nAs outras PRs seguem. Para voltar: conserte ou atualize a branch e ponha `agent:review`. [Execução]({execucao})"
    gh(f"repos/{repo}/issues/{numero}/comments", "--input", "-", entrada=json.dumps({"body": texto}))
    if quebrou:
        check_da_porta.publicar(repo, head, "", (check_da_porta.VERMELHO, "Saiu da fila de merge: precisa de conserto"))
    trocar_etiqueta(repo, numero, CORRIGIR if quebrou else PARADA)


def da_fila(passo):
    def rodar(ambiente):
        try:
            passo(ambiente)
        except (Recusa, subprocess.CalledProcessError) as erro:
            sair_da_fila(ambiente, erro)
            raise

    return rodar
