import json
import os
import re
import subprocess

from scripts.fabrica.porta import marca_do_corpo

CORRIGIR, DONO, LINHA, FOTO, PRONTA, PARADA = (
    f"fabrica:{nome}" for nome in ("corrigir", "dono", "porta", "foto", "na-fila-esperando-checks", "parada")
)
HUMANO, ROBO, CONSERTOS = "needs-a-human", ("github-actions[bot]", 41898282), 3
FEITO = re.compile(r"<!-- fabrica:conserto ([0-9a-f]{40}) -->")


class Recusa(Exception):
    pass


def git(*args):
    return subprocess.run(
        ["git", *args], capture_output=True, text=True, encoding="utf-8", errors="replace", check=True
    ).stdout


def gh(caminho, *args, entrada=None, token=None):
    comando = ["gh", "api", caminho, *args]
    saida = subprocess.run(
        comando,
        capture_output=True,
        text=True,
        encoding="utf-8",
        input=entrada,
        env={**os.environ, "GH_TOKEN": token} if token else None,
        check=True,
    ).stdout
    return json.loads(saida) if saida.strip() else None


def texto(caminho):
    return subprocess.run(
        ["gh", "api", "--allow-escape-sequences", caminho],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    ).stdout


def comentar(repo, numero, corpo):
    gh(f"repos/{repo}/issues/{numero}/comments", "--input", "-", entrada=json.dumps({"body": corpo}))


def chamar_o_conserto(repo, principal, numero, corrida=""):
    entrada = {"ref": principal, "inputs": {"numero": str(numero), "corrida": str(corrida)}}
    gh(f"repos/{repo}/actions/workflows/corrigir.yml/dispatches", "--input", "-", entrada=json.dumps(entrada))


def chamar_a_conferencia(repo, principal, numero):
    entrada = {"ref": principal, "inputs": {"numero": str(numero)}}
    gh(f"repos/{repo}/actions/workflows/revisar.yml/dispatches", "--input", "-", entrada=json.dumps(entrada))


def paginas(caminho):
    return [item for pagina in gh(caminho, "--paginate", "--slurp") for item in pagina]


def saida(ambiente, **campos):
    with open(ambiente["GITHUB_OUTPUT"], "a", encoding="utf-8") as arquivo:
        arquivo.writelines(f"{nome}={valor}\n" for nome, valor in campos.items())


def exigir_o_mesmo_corpo(pr, ambiente):
    if marca_do_corpo(pr["body"]) != ambiente["CORPO"]:
        raise Recusa("o corpo da PR mudou depois da etiqueta; ponha a etiqueta de revisar de novo")


def trocar_etiqueta(repo, numero, nova):
    atuais = {rotulo["name"] for rotulo in paginas(f"repos/{repo}/issues/{numero}/labels?per_page=100")}
    ficam = [nome for nome in atuais if not nome.startswith("fabrica:") and nome != HUMANO]
    gh(
        f"repos/{repo}/issues/{numero}/labels",
        "-X",
        "PUT",
        "--input",
        "-",
        entrada=json.dumps({"labels": [*ficam, nova] if nova else ficam}),
    )
