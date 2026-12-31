import argparse
import json
import re
import subprocess
import sys

from scripts.fabrica import diagnostico
from scripts.freios import saida_utf8
from scripts.freios.registro_texto import linhas_que_valem, valores_de

FLUXOS = ("agent-implement.yml", "agent-implement-pr.yml", "agent-review.yml", "agent-update-branch.yml")
REPO = "repos/{owner}/{repo}"
CAMPOS = "databaseId,createdAt,headBranch,headSha,displayTitle,url,conclusion"
FALHOU = ("failure", "startup_failure")


class SemLeitura(Exception):
    pass


def rodar_gh(*argumentos):
    feito = subprocess.run(["gh", *argumentos], capture_output=True, encoding="utf-8", errors="replace", check=False)
    if feito.returncode:
        raise SemLeitura(f"gh {' '.join(argumentos[:2])}: {feito.stderr.strip()}")
    return feito.stdout


def execucoes(desde, gh):
    achadas = []
    for fluxo in FLUXOS:
        filtros = ("--workflow", fluxo, "--created", f">={desde}", "--limit", "1000", "--json", CAMPOS)
        achadas.extend(json.loads(gh("run", "list", *filtros)))
    return sorted((e for e in achadas if e["conclusion"] in FALHOU), key=lambda e: e["createdAt"])


def atras(execucao, gh):
    try:
        consulta = f"{REPO}/commits?sha=main&per_page=1&until={execucao['createdAt']}"
        principal = gh("api", consulta, "--jq", ".[0].sha").strip()
        comparar = f"{REPO}/compare/{execucao['headSha']}...{principal}"
        return int(gh("api", comparar, "--jq", ".ahead_by")) > 0
    except (SemLeitura, ValueError):
        return None


def pr_do_ramo(ramo, gh):
    if ramo == "main":
        return None
    filtros = ("--head", ramo, "--state", "all", "--json", "labels,body")
    achadas = json.loads(gh("pr", "list", *filtros) or "[]")
    return achadas[0] if achadas else None


def alvo(execucao, log, gh):
    ramo, titulo = execucao["headBranch"], execucao["displayTitle"]
    if ramo != "main":
        return ramo, pr_do_ramo(ramo, gh), False
    if numero := re.search(r"\bPR_NUMBER: (\d+)", log):
        return f"#{numero[1]}", json.loads(gh("pr", "view", numero[1], "--json", "labels,body")), False
    return titulo if "#" in titulo else execucao["url"], None, True


def pede_dono(pr):
    if not pr:
        return False
    campos = [linha.texto for linha in linhas_que_valem(pr.get("body") or "")]
    etiquetas = {etiqueta["name"] for etiqueta in pr.get("labels", [])}
    return "needs-a-human" in etiquetas or "one-way" in valores_de(campos, "Door")


def ler_falha(execucao, gh):
    numero = str(execucao["databaseId"])
    try:
        log = gh("run", "view", numero, "--log-failed")
    except SemLeitura:
        log = ""
    chave, pr, sem_pr = alvo(execucao, log, gh)
    return diagnostico.Falha(
        execucao=execucao["url"],
        pr=chave,
        head=execucao["headSha"],
        log=log,
        atras=atras(execucao, gh) if "Missing required env var" in log else None,
        maquina_caiu=execucao["conclusion"] == "startup_failure",
        pede_dono=pede_dono(pr),
        sem_pr=sem_pr,
    )


def levantar(desde, gh=rodar_gh):
    falhas = [ler_falha(execucao, gh) for execucao in execucoes(desde, gh)]
    return list(zip(falhas, diagnostico.em_ordem(falhas), strict=True))


def texto(paradas):
    destinos = [parada.destino for _, parada in paradas]
    sozinhas = sum(d in (*diagnostico.AUTOMATICOS, diagnostico.ISSUE) for d in destinos)
    resumo = (
        f"{len(destinos)} falhas: {sozinhas} com destino automático, "
        f"{destinos.count(diagnostico.PERGUNTAR)} para quem decide, {destinos.count(diagnostico.CHIEF)} para o chief."
    )
    tabela = ["| Execução | Causa | Destino | Assinatura |", "|---|---|---|---|"]
    tabela += [f"| {f.execucao} | {p.causa} | {p.destino} | {p.assinatura} |" for f, p in paradas]
    return "\n".join([resumo, "", *tabela])


def main(argv):
    analisador = argparse.ArgumentParser(
        description="Anota o destino de cada execução da Fábrica que falhou. Só lê: não repete, não etiqueta, não abre."
    )
    analisador.add_argument("--desde", required=True, help="data AAAA-MM-DD")
    pedido = analisador.parse_args(argv)
    try:
        print(texto(levantar(pedido.desde)))
    except SemLeitura as erro:
        print(erro, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    saida_utf8.configurar()
    sys.exit(main(sys.argv[1:]))
