import os
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from scripts.freios.github_api import QUEM_REGISTRA, Cliente, ErroDoGitHub
from scripts.freios.registro_texto import linhas_que_valem, valores_de
from scripts.freios.sim_no_pedido import promete_conferir

DESDE = "2027-01-01"
PRAZO = timedelta(days=3)
CONFERIDA = "fabrica:conferida"
DITA = re.compile(r"(?i)^\s*Conferência:\s*(passou|falhou)\b")
PELO_FLUXO = re.compile(r"fluxo\s+`?([\w-]+\.yml)`?")
DESFEITA = "<!-- fabrica:desfazer -->"
ATRASADA = "<!-- fabrica:conferencia-atrasada -->"
CONSERTO = "<!-- fabrica:conferencia-conserto #{} -->"
BUSCA = """
query($busca:String!, $depois:String) {
  search(query:$busca, type:ISSUE, first:100, after:$depois) {
    pageInfo { hasNextPage endCursor }
    nodes { ... on PullRequest { number } }
  }
}
"""
REVERTER = """
mutation($id:ID!, $titulo:String!, $corpo:String!) {
  revertPullRequest(input:{pullRequestId:$id, title:$titulo, body:$corpo}) { revertPullRequest { number } }
}
"""


def pendentes(cliente):
    busca = f'repo:{cliente.repositorio} is:pr is:merged "Primeiro caso real" in:body'
    busca += f" -label:{CONFERIDA} merged:>={DESDE}"
    depois = None
    while True:
        achadas = cliente.graphql(BUSCA, {"busca": busca, "depois": depois})["search"]
        yield from (item["number"] for item in achadas["nodes"])
        if not achadas["pageInfo"]["hasNextPage"]:
            return
        depois = achadas["pageInfo"]["endCursor"]


def dito_na_conversa(comentarios):
    for comentario in reversed(comentarios):
        if comentario.get("author_association") not in QUEM_REGISTRA:
            continue
        if achado := DITA.match(comentario.get("body") or ""):
            return achado[1].lower()
    return None


def pelo_fluxo(cliente, pr):
    linhas = [linha.texto for linha in linhas_que_valem(pr.get("body") or "")]
    ditos = [m[1] for valor in valores_de(linhas, "Como conferir") if (m := PELO_FLUXO.match(valor))]
    if not ditos:
        return None
    desde = quote(f">{pr['merged_at']}")
    rota = f"actions/workflows/{ditos[-1]}/runs?branch={pr['base']['ref']}&created={desde}&per_page=100"
    try:
        execucoes = cliente.pedir("GET", rota)["workflow_runs"]
    except ErroDoGitHub as erro:
        if "respondeu 404 " in str(erro):
            return None
        raise
    for execucao in reversed(execucoes):
        if execucao["conclusion"] in ("success", "failure"):
            return "passou" if execucao["conclusion"] == "success" else "falhou"
    return None


def comentar(cliente, numero, texto):
    cliente.pedir("POST", f"issues/{numero}/comments", {"body": texto})


def abrir_issue(cliente, titulo, corpo, etiquetas):
    return cliente.pedir("POST", "issues", {"title": titulo, "body": corpo, "labels": etiquetas})


def conserto_de(cliente, numero):
    marca = CONSERTO.format(numero)
    pagina = 1
    while True:
        lote = cliente.pedir("GET", f"issues?state=all&labels=fabrica:conserto&per_page=100&page={pagina}")
        if achada := next((um for um in lote if marca in (um.get("body") or "")), None):
            return achada
        if len(lote) < 100:
            return None
        pagina += 1


def corpo_da_volta(repositorio, numero, issue):
    return (
        "## Para decidir\n\n"
        f"- **Muda:** volta atrás a mudança da #{numero}.\n"
        "- **Blast Radius:** o que aquela mudança entregava deixa de existir.\n"
        "- **Desfazer:** reverter esta PR.\n"
        "- **Provado:** o primeiro caso real falhou.\n"
        "- **Falta provar:** que a main volta a funcionar.\n"
        "- **Decisão:** só aprovar o merge, sem decisão de produto.\n"
        "- **Recomendo:** mesclar depois da revisão, porque o caso real falhou.\n"
        "- **Tela:** não muda\n"
        "- **Door:** two-way\n"
        "- **Atenção:** ALTA\n\n"
        f"## Summary\n\nCategoria: conserto\n\nRefs https://github.com/{repositorio}/issues/{issue}\n"
    )


def desfazer(cliente, pr):
    numero = pr["number"]
    issue = conserto_de(cliente, numero)
    if not issue:
        corpo = (
            f"{CONSERTO.format(numero)}\nO primeiro caso real da #{numero} falhou depois da mescla. "
            "Conserte a causa e refaça a mudança; a volta está na PR que desfaz."
        )
        titulo = f"Conserto: o primeiro caso real da #{numero} falhou"
        issue = abrir_issue(cliente, titulo, corpo, ["fabrica:conserto", "agent:implement"])
    corpo = corpo_da_volta(cliente.repositorio, numero, issue["number"])
    try:
        variaveis = {"id": pr["node_id"], "titulo": f"Desfaz a #{numero}", "corpo": corpo}
        volta = cliente.graphql(REVERTER, variaveis)["revertPullRequest"]["revertPullRequest"]["number"]
    except ErroDoGitHub:
        texto = (
            f"{DESFEITA}\nA Fábrica não conseguiu abrir a PR que desfaz. Reverta à mão; conserto: #{issue['number']}."
        )
        comentar(cliente, numero, texto)
        abrir_issue(cliente, f"Desfazer à mão a #{numero}", texto, ["agent:blocked"])
        return
    cliente.pedir("POST", f"issues/{volta}/labels", {"labels": ["agent:review"]})
    comentar(cliente, numero, f"{DESFEITA}\nO primeiro caso real falhou: desfaz #{volta}, conserto #{issue['number']}.")


def conferir(cliente, numero, agora):
    pr = cliente.pedir("GET", f"pulls/{numero}")
    if not pr.get("merged_at") or not promete_conferir(pr.get("body")):
        return
    comentarios = cliente.todas(f"issues/{numero}/comments")
    veredito = dito_na_conversa(comentarios) or pelo_fluxo(cliente, pr)
    marcas = [um.get("body") or "" for um in comentarios if um.get("author_association") in QUEM_REGISTRA]
    if veredito == "falhou" and not any(texto.startswith(DESFEITA) for texto in marcas):
        desfazer(cliente, pr)
    if veredito:
        cliente.pedir("POST", f"issues/{numero}/labels", {"labels": [CONFERIDA]})
        return
    atrasada = agora - datetime.fromisoformat(pr["merged_at"]) > PRAZO
    if atrasada and not any(texto.startswith(ATRASADA) for texto in marcas):
        texto = (
            f"O prazo de {PRAZO.days} dias para conferir o primeiro caso real da #{numero} acabou. "
            "Confira e comente na PR `Conferência: passou` ou `Conferência: falhou`."
        )
        abrir_issue(cliente, f"Conferir o primeiro caso real da #{numero}", texto, ["agent:blocked"])
        comentar(cliente, numero, f"{ATRASADA}\n{texto}")


def conferir_todas(cliente, agora):
    falhas = []
    for numero in list(pendentes(cliente)):
        try:
            conferir(cliente, numero, agora)
        except (ErroDoGitHub, OSError) as erro:
            falhas.append(f"#{numero}: {erro}")
    return falhas


def main(env):
    if falhas := conferir_todas(Cliente(env), datetime.now(timezone.utc)):
        raise SystemExit("não conferi: " + "; ".join(falhas))


if __name__ == "__main__":
    main(dict(os.environ))
