import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import quote

from scripts.fabrica import porteiro
from scripts.fabrica.achado import DA_CASA
from scripts.fabrica.agente import PERMISSOES
from scripts.fabrica.entrega import Recusa, exigir_sem_segredo
from scripts.freios import saida_utf8
from scripts.freios.github_api import Cliente, ErroDoGitHub

ETIQUETA = "agent:spec"
EM_ABERTO = ("needs-a-human", "agent:explore", "agent:implement", "agent:in-progress", "agent:queued", "agent:blocked")
DECIDIDO, NEBLINA, FORA = "decisions so far", "not yet specified", "out of scope"
ITEM = re.compile(r"(?:[-*+]|\d+\.)\s+")
LINK = re.compile(r"\]\(https?://|https?://|(?<![\w/])#\d+")
COMENTARIO = re.compile(r"<!--.*?-->", re.S)


def marca(numero):
    return f"<!-- spec-do-mapa:{numero} -->"


def itens(corpo, secao):
    achados, dentro = [], False
    for linha in COMENTARIO.sub("", corpo or "").splitlines():
        texto = linha.strip()
        if re.match(r"##?\s", texto):
            dentro = texto.lstrip("# ").casefold() == secao
        elif dentro and texto and not texto.startswith("#" * 3):
            if linha[0].isspace() and achados and not ITEM.match(texto):
                achados[-1] += f" {texto}"
            else:
                achados.append(ITEM.sub("", texto, count=1))
    return achados


def numeros_citados(repo, linhas):
    padrao = rf"(?:github\.com/{re.escape(repo)}/issues/|(?<![\w/])#)(\d+)"
    return {int(numero) for linha in linhas for numero in re.findall(padrao, linha)}


def com_origem(repo, linha):
    if "://" in linha:
        return linha
    links = [f"([origem](https://github.com/{repo}/issues/{n}))" for n in re.findall(r"(?<![\w/])#(\d+)", linha)]
    return " ".join([linha, *links])


def perguntas(repo, corpo, filhas):
    soltas = [linha for secao in (DECIDIDO, FORA) for linha in itens(corpo, secao) if not LINK.search(linha)]
    achadas = [f"«{linha}» está sem link. Onde isso foi decidido?" for linha in soltas]
    achadas += itens(corpo, NEBLINA)
    cobertas = numeros_citados(repo, itens(corpo, DECIDIDO) + itens(corpo, FORA))
    achadas += [
        f"[{um['title']}]({um['html_url']}) fechou sem linha no mapa. O que ficou decidido?"
        for um in filhas
        if um["number"] not in cobertas and um.get("state_reason") != "duplicate"
    ]
    if not any(LINK.search(linha) for linha in itens(corpo, DECIDIDO)):
        achadas.append("O mapa não tem nenhuma decisão com link. O que já foi decidido?")
    return achadas


def lista(linhas):
    return "\n".join(f"- {linha}" for linha in linhas) or "Nenhuma."


def montar(repo, mapa, filhas):
    corpo = mapa.get("body") or ""
    titulo = mapa["title"].translate(str.maketrans("[]", "()"))
    partes = [f"Saiu do mapa [{titulo}](https://github.com/{repo}/issues/{mapa['number']})."]
    for nome, secao in (("Decisões", DECIDIDO), ("Fora do escopo", FORA)):
        ligadas = [com_origem(repo, linha) for linha in itens(corpo, secao) if LINK.search(linha)]
        partes.append(f"## {nome}\n\n{lista(ligadas)}")
    partes.append(f"## Perguntas em aberto\n\n{lista(perguntas(repo, corpo, filhas))}")
    partes.append(marca(mapa["number"]))
    return "\n\n".join(partes) + "\n"


def etapa(filha):
    return next((um["name"] for um in filha.get("labels", []) if um["name"].startswith("wayfinder:")), None)


def pendencias(mapa, filhas):
    rotulos = {um["name"] for um in mapa["labels"]}
    if "wayfinder:map" not in rotulos:
        return ["esta issue não é um mapa (falta a etiqueta wayfinder:map)"]
    achadas = [f"etapa em aberto no mapa: {nome}" for nome in EM_ABERTO if nome in rotulos]
    for filha in filhas:
        if filha["state"] == "open":
            passo = etapa(filha)
            achadas.append(f"filha aberta: {filha['html_url']}" + (f" (etapa {passo})" if passo else ""))
    return achadas


def escreve(cliente, pessoa):
    try:
        dado = cliente.pedir("GET", f"collaborators/{pessoa['login']}/permission")
    except ErroDoGitHub:
        return False
    return (dado.get("user") or {}).get("id") == pessoa["id"] and dado["permission"] in PERMISSOES


def recusa_do_pedido(cliente, evento, mapa, ambiente):
    if ambiente.get("FABRICA_AGENTES") != porteiro.LIGADA:
        return "a Fábrica está desligada"
    if not escreve(cliente, evento["sender"]):
        return "quem pôs a etiqueta não tem escrita no repositório"
    if not escreve(cliente, mapa["user"]):
        return "quem escreveu o mapa não tem escrita no repositório"
    return None


def spec_existente(cliente, numero):
    pagina = 1
    while True:
        lote = cliente.pedir("GET", f"issues?state=all&per_page=100&page={pagina}")
        for um in lote:
            if um.get("author_association") in DA_CASA and marca(numero) in (um.get("body") or ""):
                return um["number"]
        if len(lote) < 100:
            return None
        pagina += 1


def publicar(cliente, mapa, filhas):
    repo, numero = cliente.repositorio, mapa["number"]
    existente = spec_existente(cliente, numero)
    if existente:
        return f"A spec deste mapa já existe: https://github.com/{repo}/issues/{existente}"
    titulo, corpo = f"Spec: {mapa['title']}", montar(repo, mapa, filhas)
    exigir_sem_segredo("spec", f"{titulo}\n{corpo}")
    nova = cliente.pedir("POST", "issues", {"title": titulo, "body": corpo})
    return f"Spec criada: https://github.com/{repo}/issues/{nova['number']}"


def responder(cliente, evento, mapa, ambiente):
    motivo = recusa_do_pedido(cliente, evento, mapa, ambiente)
    if motivo:
        return f"Não gerei a spec: {motivo}."
    filhas = cliente.todas(f"issues/{mapa['number']}/sub_issues")
    motivos = pendencias(mapa, filhas)
    if motivos:
        return "Não gerei a spec:\n\n" + lista(motivos) + f"\n\nResolva e ponha `{ETIQUETA}` de novo."
    try:
        return publicar(cliente, mapa, filhas)
    except Recusa as erro:
        return f"Não gerei a spec: o texto do mapa tem cara de segredo. {erro}."


def rodar(ambiente, cliente):
    evento = json.loads(Path(ambiente["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    if evento.get("action") != "labeled" or evento["label"]["name"] != ETIQUETA:
        return
    if ambiente.get("GITHUB_RUN_ATTEMPT", "1") != "1":
        print("::warning::Execução repetida não vale; ponha a etiqueta de novo.")
        return
    numero = evento["issue"]["number"]
    resposta = responder(cliente, evento, cliente.pedir("GET", f"issues/{numero}"), ambiente)
    cliente.pedir("POST", f"issues/{numero}/comments", {"body": f"{resposta}\n\n<!-- factory:status -->"})
    cliente.pedir("DELETE", f"issues/{numero}/labels/{quote(ETIQUETA, safe='')}")


if __name__ == "__main__":
    saida_utf8.configurar()
    try:
        rodar(os.environ, Cliente(os.environ))
    except ErroDoGitHub as erro:
        sys.exit(f"✗ {erro}")
