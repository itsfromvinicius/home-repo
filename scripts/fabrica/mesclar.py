import json
import subprocess
import time

from scripts.fabrica import porta, veredito
from scripts.fabrica.comum import Recusa, gh, saida

BOAS = ("success", "skipped", "neutral")
PAUSA_S, ESPERA_DO_CI_S, ESPERA_DA_MAIN_S = 20, 40 * 60, 30 * 60


def checks(repo, commit, execucao):
    paginas = gh(f"repos/{repo}/commits/{commit}/check-runs?per_page=100", "--paginate", "--slurp")
    return [um for pagina in paginas for um in pagina["check_runs"] if f"/runs/{execucao}/" not in (um["details_url"] or "")]


def estado(achados):
    ruins = sorted({um["name"] for um in achados if um["status"] == "completed" and um["conclusion"] not in BOAS})
    if ruins:
        raise Recusa("check vermelho: " + ", ".join(ruins)[:300])
    return bool(achados) and all(um["status"] == "completed" for um in achados) and any(um["conclusion"] == "success" for um in achados)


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
    if "fabrica:pronta" not in {rotulo["name"] for rotulo in pr["labels"]}:
        raise Recusa("alguém tirou a etiqueta fabrica:pronta")


def rodar_na_main(repo, fluxo, principal, commit):
    gh(f"repos/{repo}/actions/workflows/{fluxo}/dispatches", "--input", "-", entrada=json.dumps({"ref": principal}))

    def terminou():
        achadas = gh(f"repos/{repo}/actions/workflows/{fluxo}/runs?event=workflow_dispatch&head_sha={commit}")["workflow_runs"]
        return achadas[0] if achadas and achadas[0]["status"] == "completed" else None

    return esperar(terminou, ESPERA_DA_MAIN_S, f"{fluxo} na main")


def mesclar(ambiente):
    repo, numero, head = ambiente["GITHUB_REPOSITORY"], ambiente["NUMERO"], ambiente["HEAD"]
    exigir_que_pode(ambiente, gh(f"repos/{repo}/pulls/{numero}"))
    esperar(lambda: estado(checks(repo, head, ambiente["GITHUB_RUN_ID"])), ESPERA_DO_CI_S, "os checks da PR")
    pr = gh(f"repos/{repo}/pulls/{numero}")
    exigir_que_pode(ambiente, pr)
    if pr["draft"]:
        subprocess.run(["gh", "pr", "ready", numero, "--repo", repo], check=True)
    subprocess.run(["gh", "pr", "merge", numero, "--repo", repo, "--merge", "--match-head-commit", head], check=True)
    commit = gh(f"repos/{repo}/pulls/{numero}")["merge_commit_sha"]
    saida(ambiente, commit=commit)
    for fluxo in ambiente["FLUXOS_DA_MAIN"].split():
        feita = rodar_na_main(repo, fluxo, ambiente["PRINCIPAL"], commit)
        if feita["conclusion"] != "success":
            raise Recusa(f"a main ficou vermelha depois do merge: {feita['html_url']}")
