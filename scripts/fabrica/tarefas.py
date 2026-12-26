import json
import time

from scripts.fabrica.comum import Recusa, gh, paginas, trocar_etiqueta

FILA_DO_SPEC, EM_REVISAO = "agent-implement-spec.yml", "agent:in-review"
PAUSA_S, ESPERA_DO_MERGE_S = 5, 3 * 60
CAMPOS = "merged baseRefName url mergeCommit{oid} closingIssuesReferences(first:50){nodes{number state repository{nameWithOwner} labels(first:50){nodes{name}}}}"


def ler(repo, numero):
    dono, nome = repo.split("/")
    texto = "query($d:String!,$n:String!,$p:Int!){repository(owner:$d,name:$n){pullRequest(number:$p){" + CAMPOS + "}}}"
    dita = gh(
        "graphql",
        "--input",
        "-",
        entrada=json.dumps({"query": texto, "variables": {"d": dono, "n": nome, "p": int(numero)}}),
    )
    return dita["data"]["repository"]["pullRequest"]


def esperar_o_merge(repo, numero, principal):
    fim = time.monotonic() + ESPERA_DO_MERGE_S
    while not (pr := ler(repo, numero))["merged"]:
        if time.monotonic() > fim:
            raise Recusa(f"a PR #{numero} não entrou; as tarefas dela ficam abertas")
        time.sleep(PAUSA_S)
    if pr["baseRefName"] != principal:
        raise Recusa(f"a PR #{numero} entrou em {pr['baseRefName']}, não em {principal}; as tarefas ficam abertas")
    return pr


def filhas_abertas(repo, numero):
    return [
        uma
        for uma in paginas(f"repos/{repo}/issues?labels=spec:{numero}&state=open&per_page=100")
        if "pull_request" not in uma
    ]


def fechar(repo, numero, pr):
    marca = f"<!-- fabrica:fechou {pr['mergeCommit']['oid']} -->"
    if not any(marca in (um["body"] or "") for um in paginas(f"repos/{repo}/issues/{numero}/comments?per_page=100")):
        texto = f"Feita: {pr['url']} entrou na {pr['baseRefName']} no commit {pr['mergeCommit']['oid']}. {marca}"
        gh(f"repos/{repo}/issues/{numero}/comments", "--input", "-", entrada=json.dumps({"body": texto}))
    gh(
        f"repos/{repo}/issues/{numero}",
        "--method",
        "PATCH",
        "--input",
        "-",
        entrada=json.dumps({"state": "closed", "state_reason": "completed"}),
    )


def fechar_as_ligadas(repo, pr):
    specs = set()
    for uma in pr["closingIssuesReferences"]["nodes"]:
        if uma["repository"]["nameWithOwner"].lower() != repo.lower():
            continue
        rotulos = {rotulo["name"] for rotulo in uma["labels"]["nodes"]}
        specs |= {nome.removeprefix("spec:") for nome in rotulos if nome.startswith("spec:")}
        if uma["state"] == "OPEN" and not filhas_abertas(repo, uma["number"]):
            fechar(repo, uma["number"], pr)
        if EM_REVISAO in rotulos:
            gh(f"repos/{repo}/issues/{uma['number']}/labels/{EM_REVISAO}", "--method", "DELETE")
    return sorted(specs)


def seguir_o_spec(repo, spec, pr):
    if filhas_abertas(repo, spec):
        gh(
            f"repos/{repo}/actions/workflows/{FILA_DO_SPEC}/dispatches",
            "--input",
            "-",
            entrada=json.dumps({"ref": pr["baseRefName"], "inputs": {"spec_issue": spec}}),
        )
    elif gh(f"repos/{repo}/issues/{spec}")["state"] == "open":
        fechar(repo, spec, pr)


def tarefas(ambiente):
    repo, numero = ambiente["GITHUB_REPOSITORY"], ambiente["NUMERO"]
    pr = esperar_o_merge(repo, numero, ambiente["PRINCIPAL"])
    trocar_etiqueta(repo, numero, None)
    for spec in fechar_as_ligadas(repo, pr):
        seguir_o_spec(repo, spec, pr)
