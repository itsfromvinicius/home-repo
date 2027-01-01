import argparse
import json
import re
import subprocess
from collections import Counter

from scripts.fabrica import diagnostico as d
from scripts.fabrica import estado, tentativas
from scripts.freios import saida_utf8
from scripts.freios.execucao_da_pr import da_proposta
from scripts.freios.github_api import corpos_em_ordem

FLUXOS = ("agent-implement.yml", "agent-implement-pr.yml", "agent-review.yml", "agent-update-branch.yml")
FALHOU = ("failure", "startup_failure", "cancelled")
CAMPOS = "databaseId,createdAt,headBranch,headSha,conclusion,displayTitle,event"
CAMPOS_DA_PR = "number,headRefOid,labels,body"
USO = "Anota causa e destino das execuções da Fábrica que falharam. Só lê: não repete, não etiqueta, não abre issue."


def ponta(item):
    dados = {"event": item.get("event"), "head_branch": item["headBranch"], "display_title": item.get("displayTitle")}
    return da_proposta({**dados, "head_sha": item["headSha"]})["head_sha"]


def execucoes(desde, gh):
    achadas = []
    for fluxo in FLUXOS:
        lista = gh("run", "list", "--workflow", fluxo, "--created", f">={desde}", "--limit", "1000", "--json", CAMPOS)
        achadas += [
            dict(item, fluxo=fluxo, headSha=ponta(item)) for item in json.loads(lista) if item["conclusion"] in FALHOU
        ]
    return sorted(achadas, key=lambda item: item["createdAt"])


def pr_da_execucao(execucao, log, gh):
    ramo = execucao["headBranch"]
    if ramo != "main":
        achadas = json.loads(gh("pr", "list", "--head", ramo, "--state", "all", "--json", CAMPOS_DA_PR))
        return ramo, achadas[0] if achadas else None
    if numero := re.search(r"\bPR_NUMBER: (\d+)", log):
        return f"#{numero[1]}", json.loads(gh("pr", "view", numero[1], "--json", CAMPOS_DA_PR))
    return f"execução {execucao['databaseId']}", None


def pede_dono(pr, gh):
    if not pr:
        return False
    registros = []
    for caminho in (f"issues/{pr['number']}/comments", f"pulls/{pr['number']}/reviews"):
        paginas = json.loads(gh("api", f"repos/{{owner}}/{{repo}}/{caminho}", "--paginate", "--slurp"))
        registros += [item for pagina in paginas for item in pagina]
    dados = {
        "etiquetas": {item["name"] for item in pr["labels"]},
        "corpo": pr["body"] or "",
        "registros": corpos_em_ordem(registros),
        "head": pr["headRefOid"],
    }
    return d.espera_pessoa(dados) is not None


def anotar(execucao, gh):
    try:
        lida = d.ler(execucao["databaseId"], gh=gh)
    except subprocess.CalledProcessError:
        achado = d.Diagnostico(d.DESCONHECIDA, "desconhecida: log ilegível", "o gh não entregou o log")
        return tentativas.Tentativa(f"execução {execucao['databaseId']}", execucao["headSha"], achado)
    chave_da_pr, pr = pr_da_execucao(execucao, lida.log, gh)
    achado = d.diagnosticar(lida)
    if achado.causa in tentativas.POR_PR and pede_dono(pr, gh):
        achado = d.Diagnostico(d.DECISAO, "pergunta-na-pr", "a PR espera uma pessoa")
    return tentativas.Tentativa(chave_da_pr, execucao["headSha"], achado)


def levantar(desde, gh=estado.gh):
    linhas, historico = [], []
    for execucao in execucoes(desde, gh):
        tentativa = tentativas.com_limite(anotar(execucao, gh), historico)
        historico.append(tentativa)
        linhas.append((execucao, tentativa.achado))
    return linhas


def texto(linhas):
    contagem = Counter(achado.destino for _, achado in linhas)
    defeitos = [achado.chave for _, achado in linhas if achado.causa == d.DEFEITO]
    resumo = [f"{len(linhas)} falhas", *(f"- {total}: {destino}" for destino, total in contagem.most_common())]
    resumo.append(f"{len(defeitos)} defeitos da Fábrica em {len(set(defeitos))} chaves (uma issue por chave)")
    tabela = ["| Execução | Fluxo | Causa | Destino | Chave | Evidência |", "|---|---|---|---|---|---|"]
    for execucao, achado in linhas:
        evidencia = achado.evidencia[:110].replace("|", "¦")
        colunas = (execucao["databaseId"], execucao["fluxo"].removesuffix(".yml"), achado.causa)
        colunas += (achado.destino, achado.chave, evidencia)
        tabela.append(f"| {' | '.join(map(str, colunas))} |")
    return "\n".join([*resumo, "", *tabela])


def main(argumentos=None, gh=estado.gh):
    leitor = argparse.ArgumentParser(description=USO)
    leitor.add_argument("--desde", required=True, help="data AAAA-MM-DD")
    print(texto(levantar(leitor.parse_args(argumentos).desde, gh)))


if __name__ == "__main__":
    saida_utf8.configurar()
    main()
