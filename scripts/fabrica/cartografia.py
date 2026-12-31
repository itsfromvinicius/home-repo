import json
import os

from scripts.fabrica import etapa
from scripts.fabrica.entrega import Recusa


def mostrar(plano):
    linhas = [f"### {etapa.texto(plano['titulo'])}"]
    for campo in ("destino", "notas", "neblina", "fora"):
        linhas.append(f"**{campo.capitalize()}:** {etapa.texto(plano[campo])}")
    filhos = plano["filhos"]
    if not isinstance(filhos, list) or len(filhos) > 100:
        raise Recusa("filhos inválidos")
    listar(filhos, linhas)
    bruto = json.dumps(plano, ensure_ascii=False)
    if "```" in bruto:
        raise Recusa("delimitador reservado")
    linhas.append(f"<details><summary>Plano para retomada</summary>\n\n```json\n{bruto}\n```\n</details>")
    return "\n\n".join(linhas)


def listar(filhos, linhas):
    for i, f in enumerate(filhos, 1):
        if f["tipo"] not in ("research", "grilling", "prototype", "benchmark", "task"):
            raise Recusa("tipo de ticket inválido")
        linha = f"{i}. {etapa.texto(f['titulo'])} ({f['tipo']}): {etapa.texto(f['pergunta'])}"
        for dep in f["depende"]:
            if type(dep) != int or not 1 <= dep < i:
                raise Recusa("ordene os bloqueadores antes dos bloqueados")
            linha += " — espera " + filhos[dep - 1]["titulo"]
        if f["tipo"] == "research" and not any(g["tipo"] == "grilling" and i in g["depende"] for g in filhos):
            raise Recusa("pesquisa sem entrevista")
        linhas.append(linha)


def existentes(git, robo):
    pagina = 1
    while True:
        lote = git.pedir("GET", f"issues?state=all&per_page=100&page={pagina}")
        for item in lote:
            if "pull_request" not in item and item["user"]["id"] == robo:
                yield item
        if len(lote) < 100:
            return
        pagina += 1


def ligar(git, rota, chave, item):
    if not any(x["id"] == item["id"] for x in git.todas(rota)):
        git.pedir("POST", rota, {chave: item["id"]})


def criar(git, origem, robo, plano):
    etapa.privacidade([mostrar(plano)])
    marcas = {(x["body"] or "").partition("\n")[0]: x for x in existentes(git, robo)}

    def issue(i, tipo, titulo, corpo):
        marca = f"<!-- chart {origem} {i} -->"
        if marca in marcas:
            return marcas[marca]
        return git.pedir("POST", "issues", dict(title=titulo, labels=["wayfinder:" + tipo], body=marca + "\n" + corpo))

    corpo = (
        f"## Destination\n\n{plano['destino']}\n\n## Notes\n\n{plano['notas']}\n\n"
        f"## Decisions so far\n\n## Not yet specified\n\n{plano['neblina']}\n\n## Out of scope\n\n{plano['fora']}"
    )
    mapa = issue(0, "map", plano["titulo"], corpo)
    filhos = []
    for i, f in enumerate(plano["filhos"], 1):
        filho = issue(i, f["tipo"], f["titulo"], "## Question\n\n" + f["pergunta"])
        ligar(git, f"issues/{mapa['number']}/sub_issues", "sub_issue_id", filho)
        filhos.append(filho)
    for filho, f in zip(filhos, plano["filhos"], strict=True):
        for dep in f["depende"]:
            ligar(git, f"issues/{filho['number']}/dependencies/blocked_by", "issue_id", filhos[dep - 1])
    if os.environ.get("FABRICA_MAPA") == "ligada":
        git.pedir("POST", f"issues/{mapa['number']}/labels", {"labels": ["agent:map"]})
    return mapa
