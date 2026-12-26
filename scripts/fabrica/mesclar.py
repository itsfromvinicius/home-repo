import json
import subprocess
import time

from scripts.fabrica import porta, veredito
from scripts.fabrica.comum import Recusa, exigir_o_mesmo_corpo, gh, saida

BOAS = ("success", "skipped", "neutral")
REGISTRO, FILA_DO_SPEC = "Registro da PR", "agent-implement-spec.yml"
EXIGIDOS = ("Freios", "Auditoria de dependências", "Regras dos freios", REGISTRO, *(f"Testes ({parte} de 4)" for parte in range(1, 5)))
PAUSA_S, ESPERA_DO_REGISTRO_S, ESPERA_DO_CI_S, ESPERA_DA_MAIN_S = 20, 10 * 60, 40 * 60, 30 * 60


def checks(repo, commit):
    paginas = gh(f"repos/{repo}/commits/{commit}/check-runs?per_page=100", "--paginate", "--slurp")
    ultimos = {}
    for um in sorted((um for pagina in paginas for um in pagina["check_runs"]), key=lambda um: um["id"]):
        ultimos[um["name"]] = um
    return ultimos


def estado(ultimos, registro_a_caminho):
    ruins = {nome for nome, um in ultimos.items() if um["status"] == "completed" and um["conclusion"] not in BOAS}
    if registro_a_caminho and ruins == {REGISTRO}:
        return False
    if ruins:
        raise Recusa("check vermelho: " + ", ".join(sorted(ruins))[:300])
    verdes = {nome for nome, um in ultimos.items() if um["conclusion"] == "success"}
    return all(um["status"] == "completed" for um in ultimos.values()) and verdes.issuperset(EXIGIDOS)


def esperar_os_checks(repo, head):
    limite = time.monotonic() + ESPERA_DO_REGISTRO_S
    esperar(lambda: estado(checks(repo, head), time.monotonic() < limite), ESPERA_DO_CI_S, "os checks da PR")


def esperar(pronto, limite, oque):
    fim = time.monotonic() + limite
    while True:
        time.sleep(PAUSA_S)
        achado = pronto()
        if achado:
            return achado
        if time.monotonic() > fim:
            raise Recusa(f"passou do tempo esperando {oque}")


def exigir_que_pode(ambiente, pr):
    revisao, decidida = json.loads(ambiente["REVISAO"]), json.loads(ambiente["PORTA"])
    if revisao["veredito"] != veredito.LIMPO or decidida["qual"] != porta.IDA_E_VOLTA:
        raise Recusa("só entra sozinha a PR limpa e de ida e volta")
    if pr["head"]["sha"] != ambiente["HEAD"] or pr["state"] != "open" or pr["base"]["ref"] != ambiente["PRINCIPAL"]:
        raise Recusa("a PR mudou depois da revisão")
    exigir_o_mesmo_corpo(pr, ambiente)
    if porta.porta_do_autor(pr["body"])[0] != porta.IDA_E_VOLTA:
        raise Recusa("o corpo já não diz two-way")
    if "fabrica:pronta" not in {rotulo["name"] for rotulo in pr["labels"]}:
        raise Recusa("alguém tirou a etiqueta fabrica:pronta")


def rodar_na_main(repo, fluxo, principal, commit):
    gh(f"repos/{repo}/actions/workflows/{fluxo}/dispatches", "--input", "-", entrada=json.dumps({"ref": principal}))

    def terminou():
        achadas = gh(f"repos/{repo}/actions/workflows/{fluxo}/runs?event=workflow_dispatch&head_sha={commit}")["workflow_runs"]
        return achadas[0] if achadas and achadas[0]["status"] == "completed" else None

    return esperar(terminou, ESPERA_DA_MAIN_S, f"{fluxo} na main")


def tarefas(repo, numero):
    dono, nome = repo.split("/")
    campos = "closingIssuesReferences(first:50){nodes{number state repository{nameWithOwner} labels(first:50){nodes{name}}}}"
    texto = "query($d:String!,$n:String!,$p:Int!){repository(owner:$d,name:$n){pullRequest(number:$p){" + campos + "}}}"
    dita = gh("graphql", "--input", "-", entrada=json.dumps({"query": texto, "variables": {"d": dono, "n": nome, "p": int(numero)}}))
    achadas = dita["data"]["repository"]["pullRequest"]["closingIssuesReferences"]["nodes"]
    return [uma for uma in achadas if uma["repository"]["nameWithOwner"].lower() == repo.lower()]


def fechar(repo, feitas):
    for uma in feitas:
        if uma["state"] == "OPEN":
            gh(f"repos/{repo}/issues/{uma['number']}", "--method", "PATCH", "--input", "-", entrada=json.dumps({"state": "closed", "state_reason": "completed"}))


def acordar_a_fila(repo, principal, feitas):
    etiquetas = {rotulo["name"] for uma in feitas for rotulo in uma["labels"]["nodes"]}
    for spec in sorted(nome.removeprefix("spec:") for nome in etiquetas if nome.startswith("spec:")):
        gh(f"repos/{repo}/actions/workflows/{FILA_DO_SPEC}/dispatches", "--input", "-", entrada=json.dumps({"ref": principal, "inputs": {"spec_issue": spec}}))


def mesclar(ambiente):
    repo, numero, head = ambiente["GITHUB_REPOSITORY"], ambiente["NUMERO"], ambiente["HEAD"]
    exigir_que_pode(ambiente, gh(f"repos/{repo}/pulls/{numero}"))
    esperar_os_checks(repo, head)
    pr = gh(f"repos/{repo}/pulls/{numero}")
    exigir_que_pode(ambiente, pr)
    if pr["draft"]:
        subprocess.run(["gh", "pr", "ready", numero, "--repo", repo], check=True)
    subprocess.run(["gh", "pr", "merge", numero, "--repo", repo, "--merge", "--match-head-commit", head], check=True)
    commit = gh(f"repos/{repo}/pulls/{numero}")["merge_commit_sha"]
    saida(ambiente, commit=commit)
    feitas = tarefas(repo, numero)
    fechar(repo, feitas)
    for fluxo in ambiente["FLUXOS_DA_MAIN"].split():
        feita = rodar_na_main(repo, fluxo, ambiente["PRINCIPAL"], commit)
        if feita["conclusion"] != "success":
            raise Recusa(f"a main ficou vermelha depois do merge: {feita['html_url']}")
    acordar_a_fila(repo, ambiente["PRINCIPAL"], feitas)
