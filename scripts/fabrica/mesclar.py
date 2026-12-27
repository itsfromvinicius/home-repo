import json
import re
import subprocess
import time

from scripts.fabrica import check_da_porta, falha, porta
from scripts.fabrica.comum import (
    CORRIGIR,
    PARADA,
    PRONTA,
    Recusa,
    chamar_o_conserto,
    comentar,
    gh,
    saida,
    trocar_etiqueta,
)

REGISTRO, SUITE, PORTEIRO = "Registro da PR", "freios.yml", "liberar"
DA_SUITE = (
    "Freios",
    "Auditoria de dependências",
    "Regras dos freios",
    *(f"Testes ({parte} de 4)" for parte in range(1, 5)),
)
EXIGIDOS = (*DA_SUITE, REGISTRO, check_da_porta.NOME)
CORRIDA = re.compile(r"/actions/runs/(\d+)")
PAUSA_S, ESPERA_DO_REGISTRO_S, ESPERA_DO_CI_S, VOLTAS = 20, 10 * 60, 40 * 60, 5
ESPERA_DO_DISPARO_S, DISPAROS = 2 * 60, 3


class Vermelha(Recusa):
    def __init__(self, motivo, corrida=""):
        super().__init__(motivo)
        self.corrida = corrida


def vermelhos(ultimos):
    return {
        nome: um
        for nome, um in ultimos.items()
        if um["status"] == "completed" and um["conclusion"] not in falha.BOAS and nome != PORTEIRO
    }


def preso(nome, um):
    return nome not in EXIGIDOS and um["status"] != "completed" and um["conclusion"] == "success"


def verdes(ultimos):
    passaram = {nome for nome, um in ultimos.items() if um["conclusion"] == "success"}
    acabaram = all(um["status"] == "completed" or preso(nome, um) for nome, um in ultimos.items())
    return acabaram and passaram.issuperset(EXIGIDOS)


def ler_checks(repo, head):
    ultimos = check_da_porta.ultimos(repo, head)
    if any(preso(nome, um) for nome, um in ultimos.items()):
        time.sleep(PAUSA_S)
        ultimos = check_da_porta.ultimos(repo, head)
    return ultimos


def esperar_ate(pronto, limite, oque):
    fim = time.monotonic() + limite
    while True:
        time.sleep(PAUSA_S)
        achado = pronto()
        if achado:
            return achado
        if time.monotonic() > fim:
            raise Recusa(f"passou do tempo esperando {oque}")


def repetir_ou_recusar(repo, corrida):
    feita = gh(f"repos/{repo}/actions/runs/{corrida}")
    if feita["status"] != "completed":
        return
    classe, _ = falha.ler(repo, corrida)
    onde = feita["html_url"]
    if classe == falha.DEFEITO:
        raise Vermelha(f"check vermelho: {onde}", corrida)
    if classe == falha.FILA:
        raise Recusa(f"só o freio de autoria reprovou, e isso não é defeito do código da PR: {onde}")
    if feita["run_attempt"] > falha.REPETICOES:
        raise Recusa(f"falha de máquina que não passou em {falha.REPETICOES} repetições: {onde}")
    falha.repetir(repo, corrida)


def prontos(repo, head, registro_a_caminho):
    ultimos = ler_checks(repo, head)
    ruins = vermelhos(ultimos)
    da_suite = {
        achado[1]
        for um in ruins.values()
        if (achado := CORRIDA.search(um.get("details_url") or "")) and um["name"] != REGISTRO
    }
    for corrida in sorted(da_suite):
        repetir_ou_recusar(repo, corrida)
    if ruins and not da_suite and not (registro_a_caminho and set(ruins) == {REGISTRO}):
        raise Recusa("check vermelho que o conserto não alcança: " + ", ".join(sorted(ruins))[:300])
    return not ruins and verdes(ultimos)


def esperar(ambiente):
    repo, head = ambiente["GITHUB_REPOSITORY"], ambiente["HEAD"]
    limite = time.monotonic() + ESPERA_DO_REGISTRO_S
    esperar_ate(lambda: prontos(repo, head, time.monotonic() < limite), ESPERA_DO_CI_S, "os checks da PR")


def exigir_que_pode(ambiente):
    repo, head = ambiente["GITHUB_REPOSITORY"], ambiente["HEAD"]
    pr = gh(f"repos/{repo}/pulls/{ambiente['NUMERO']}")
    if pr["head"]["sha"] != head or pr["state"] != "open" or pr["base"]["ref"] != ambiente["PRINCIPAL"]:
        raise Recusa("a PR mudou depois da revisão")
    if PRONTA not in {rotulo["name"] for rotulo in pr["labels"]}:
        raise Recusa(f"alguém tirou a etiqueta {PRONTA}")
    if not check_da_porta.aberta(repo, head, porta.marca_do_corpo(pr["body"])):
        raise Recusa("o check Porta não está verde para este commit e este corpo")
    if not verdes(ler_checks(repo, head)):
        raise Recusa("falta um check verde neste commit")
    return pr


def ponta(repo, ramo):
    return gh(f"repos/{repo}/git/ref/heads/{ramo}")["object"]["sha"]


def criar_ramo(repo, ramo, commit):
    gh(f"repos/{repo}/git/refs", "--input", "-", entrada=json.dumps({"ref": f"refs/heads/{ramo}", "sha": commit}))


def apagar_ramo(repo, ramo):
    gh(f"repos/{repo}/git/refs/heads/{ramo}", "--method", "DELETE")


def somar(ambiente, rascunho, antes, dono):
    repo, titulo = ambiente["GITHUB_REPOSITORY"], f"Merge pull request #{ambiente['NUMERO']}"
    try:
        junto = gh(
            f"repos/{repo}/merges",
            "--input",
            "-",
            entrada=json.dumps({"base": rascunho, "head": ambiente["HEAD"], "commit_message": titulo}),
        )
    except subprocess.CalledProcessError as erro:
        if "409" not in (erro.stderr or ""):
            raise
        raise Vermelha("a PR tem conflito com a main de agora") from erro
    if not junto:
        raise Recusa("a main já tem este commit")
    autor = {"name": dono["login"], "email": f"{dono['id']}+{dono['login']}@users.noreply.github.com"}
    return gh(
        f"repos/{repo}/git/commits",
        "--input",
        "-",
        entrada=json.dumps(
            {
                "message": titulo,
                "tree": junto["commit"]["tree"]["sha"],
                "parents": [antes, ambiente["HEAD"]],
                "author": autor,
            }
        ),
    )["sha"]


def corridas(repo, soma):
    pedido = f"repos/{repo}/actions/workflows/{SUITE}/runs?event=workflow_dispatch&head_sha={soma}"
    return gh(pedido)["workflow_runs"]


def pedir_os_testes(repo, ramo):
    try:
        gh(f"repos/{repo}/actions/workflows/{SUITE}/dispatches", "--input", "-", entrada=json.dumps({"ref": ramo}))
    except subprocess.CalledProcessError as erro:
        if "422" not in (erro.stderr or ""):
            raise


def disparar(repo, ramo, soma):
    for _ in range(DISPAROS):
        pedir_os_testes(repo, ramo)
        fim = time.monotonic() + ESPERA_DO_DISPARO_S
        while time.monotonic() < fim:
            time.sleep(PAUSA_S)
            if corridas(repo, soma):
                return
    raise Recusa(f"o teste da soma {soma} não começou em {DISPAROS} disparos")


def testar(repo, ramo, soma):
    disparar(repo, ramo, soma)

    def passou():
        achadas = corridas(repo, soma)
        if not achadas or achadas[0]["status"] != "completed":
            return False
        if achadas[0]["conclusion"] != "success":
            repetir_ou_recusar(repo, achadas[0]["id"])
        return achadas[0]["conclusion"] == "success"

    esperar_ate(passou, ESPERA_DO_CI_S, "os testes da soma")


def levar_os_checks(repo, head, soma):
    da_pr = check_da_porta.ultimos(repo, head)
    for nome in (REGISTRO, check_da_porta.NOME):
        texto = f"Copiado do commit {head} da PR, que entrou nesta soma."
        check_da_porta.gravar(
            repo,
            soma,
            {"name": nome, "conclusion": da_pr[nome]["conclusion"], "output": {"title": texto, "summary": texto}},
        )


def avancar(repo, principal, antes, soma):
    try:
        gh(
            f"repos/{repo}/git/refs/heads/{principal}",
            "--method",
            "PATCH",
            "--input",
            "-",
            entrada=json.dumps({"sha": soma, "force": False}),
        )
    except subprocess.CalledProcessError as erro:
        agora = ponta(repo, principal)
        if agora == antes:
            raise Recusa(f"a proteção da {principal} recusou a soma: {(erro.stderr or '')[:300]}") from erro
        return agora == soma
    return True


def tentar(ambiente, ramo):
    repo, principal = ambiente["GITHUB_REPOSITORY"], ambiente["PRINCIPAL"]
    dono = exigir_que_pode(ambiente)["base"]["repo"]["owner"]
    antes = ponta(repo, principal)
    rascunho = f"{ramo}-rascunho"
    criar_ramo(repo, rascunho, antes)
    try:
        soma = somar(ambiente, rascunho, antes, dono)
    finally:
        apagar_ramo(repo, rascunho)
    criar_ramo(repo, ramo, soma)
    try:
        testar(repo, ramo, soma)
        exigir_que_pode(ambiente)
        levar_os_checks(repo, ambiente["HEAD"], soma)
        return soma if avancar(repo, principal, antes, soma) else None
    finally:
        apagar_ramo(repo, ramo)


def juntar(ambiente):
    numero = ambiente["NUMERO"]
    voltas = (
        tentar(ambiente, f"fila/{numero}-{ambiente['GITHUB_RUN_ID']}-{ambiente.get('TENTATIVA', '0')}{volta}")
        for volta in range(VOLTAS)
    )
    soma = next((soma for soma in voltas if soma), None)
    if not soma:
        raise Recusa(f"a main não aceitou a soma em {VOLTAS} tentativas")
    saida(ambiente, commit=soma)


def sair_da_fila(ambiente, erro):
    repo, numero, head = ambiente["GITHUB_REPOSITORY"], ambiente["NUMERO"], ambiente["HEAD"]
    quebrou = isinstance(erro, Vermelha)
    motivo = str(erro) if isinstance(erro, Recusa) else f"o GitHub recusou um pedido: {(erro.stderr or '')[:300]}"
    execucao = f"https://github.com/{repo}/actions/runs/{ambiente['GITHUB_RUN_ID']}"
    segue = (
        "O agente do conserto já foi chamado." if quebrou else "Precisa de gente. Para voltar, ponha `agent:review`."
    )
    comentar(
        repo,
        numero,
        f"Saiu da fila de merge, no commit {head}: {motivo}.\n{segue} As outras PRs seguem. [Execução]({execucao})",
    )
    trocar_etiqueta(repo, numero, CORRIGIR if quebrou else PARADA)
    if quebrou:
        check_da_porta.publicar(repo, head, "", (check_da_porta.VERMELHO, "Saiu da fila de merge: em conserto"))
        chamar_o_conserto(repo, ambiente["PRINCIPAL"], numero, erro.corrida)


def do_github(erro):
    return isinstance(erro, subprocess.CalledProcessError) and re.search(
        r"HTTP 5\d\d|timeout|connection", erro.stderr or "", re.IGNORECASE
    )


def da_fila(passo):
    def rodar(ambiente):
        for volta in range(falha.REPETICOES + 1):
            try:
                return passo({**ambiente, "TENTATIVA": str(volta)})
            except (Recusa, subprocess.CalledProcessError) as erro:
                if do_github(erro) and volta < falha.REPETICOES:
                    time.sleep(PAUSA_S)
                    continue
                sair_da_fila(ambiente, erro)
                raise
        return None

    return rodar
