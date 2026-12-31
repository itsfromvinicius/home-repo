import re
import subprocess

from scripts.fabrica.entrega import exigir_sem_segredo

TIPO = "wayfinder:research"
SECAO = re.compile(r"(?ms)^## Decisions so far[ \t]*$.*?(?=^## |\Z)")
RESUMO = 200


def nomes(issue):
    return {um["name"] for um in issue["labels"]}


def resumo(texto):
    linha = " ".join(texto.split())
    return linha if len(linha) <= RESUMO else linha[:RESUMO].rsplit(" ", 1)[0] + "…"


def linha_do_mapa(item, ticket, url):
    titulo = ticket["title"].translate(str.maketrans("[]", "()"))
    linha = f"- [{titulo}]({url}): {resumo(item['comment'])}"
    aprendizado = item["material"]["learning"]
    if aprendizado["kind"] == "product":
        linha += f" Pergunta em aberto: {aprendizado['question']}"
    exigir_sem_segredo("mapa", linha)
    return linha


def com_a_linha(corpo, linha):
    secao = SECAO.search(corpo)
    antes = secao[0].rstrip()
    vao = "\n" if antes.splitlines()[-1].startswith("- ") else "\n\n"
    resto = corpo[secao.end() :]
    return corpo[: secao.start()] + antes + vao + linha + ("\n\n" if resto else "\n") + resto


def mapa_do_ticket(api, repo, numero):
    try:
        pai = api(f"issues/{numero}/parent")
    except subprocess.CalledProcessError as erro:
        if "HTTP 404" not in (erro.stderr or ""):
            raise
        return None
    do_repo = pai["html_url"] == f"https://github.com/{repo}/issues/{pai['number']}"
    if do_repo and "wayfinder:map" in nomes(pai) and SECAO.search(pai["body"] or ""):
        return pai
    return None


def registrar(api, repo, item):
    numero = item["number"]
    ticket = api(f"issues/{numero}")
    if item["kind"] != "research" or TIPO not in nomes(ticket):
        return
    mapa = mapa_do_ticket(api, repo, numero)
    if mapa is None:
        return f"#{numero}: sem mapa com Decisions so far. O ticket ficou aberto."
    url = f"https://github.com/{repo}/issues/{numero}"
    corpo = mapa["body"].replace("\r\n", "\n")
    if f"({url})" not in SECAO.search(corpo)[0]:
        novo = com_a_linha(corpo, linha_do_mapa(item, ticket, url))
        api(f"issues/{mapa['number']}", metodo="PATCH", body=novo)
    api(f"issues/{numero}", metodo="PATCH", state="closed", state_reason="completed")
