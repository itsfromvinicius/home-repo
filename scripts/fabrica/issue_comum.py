import re

from scripts.fabrica.entrega import Recusa

MARCA_DO_MAPA = re.compile(r"<!-- spec-do-mapa:(\d+) -->\s*\Z")
CABECA_DO_MAPA = re.compile(r"# Especificação · (\d+)\n")
DE_SPEC = re.compile(r"^## (?:Histórias(?: de usuário)?|Decisões de implementação)\s*$", re.M)
SECAO = re.compile(r"##+\s+(?:Pronto quando|Critérios(?: de (?:pronto|aceite))?)\s*:?\s*", re.I)
TITULO = re.compile(r"(#{1,6})\s")
CERCA = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")
ITEM = re.compile(r"(?:[-*+]|\d+[.)])\s+(?:\[[ xX]\]\s*)?(.*)")
REAPLIQUE = "e reaplique a etiqueta de divisão."


class FaltaDecisao(Recusa):
    pass


def linhas(spec):
    cerca = ""
    for linha in re.sub(r"<!--.*?-->", "", spec.get("body") or "", flags=re.S).splitlines():
        marca = CERCA.fullmatch(linha)
        if cerca:
            yield linha, True
            if marca and marca[1].startswith(cerca) and not marca[2].strip():
                cerca = ""
        else:
            cerca = marca[1] if marca else ""
            yield linha, bool(marca)


def tem_secao(spec):
    return any(SECAO.fullmatch(linha) for linha, codigo in linhas(spec) if not codigo)


def comum(spec):
    corpo = spec.get("body") or ""
    if MARCA_DO_MAPA.search(corpo) or CABECA_DO_MAPA.match(corpo) or corpo.startswith("Saiu do mapa ["):
        return False
    return tem_secao(spec) or not DE_SPEC.search(corpo)


def separar(spec):
    pedido, secao, nivel = [], [], 0
    for linha, codigo in linhas(spec):
        titulo = None if codigo else TITULO.match(linha)
        if titulo:
            if not nivel or len(titulo[1]) <= nivel:
                nivel = len(titulo[1]) if SECAO.fullmatch(linha) else 0
        elif not nivel:
            pedido.append(linha)
        elif not codigo:
            secao.append(linha)
    return "\n".join(pedido).strip(), secao


def criterios(spec):
    pedido, secao = separar(spec)
    itens = []
    for linha in secao:
        if achado := ITEM.fullmatch(linha):
            itens.append(achado[1].strip())
        elif itens and linha[:1].isspace() and linha.strip():
            itens[-1] = f"{itens[-1]} {linha.strip()}"
    itens = [item for item in itens if item]
    if not itens:
        raise FaltaDecisao(
            "Quais são os critérios de pronto? Escreva na issue uma seção `## Pronto quando` "
            f"com um item por linha {REAPLIQUE}"
        )
    if not pedido:
        raise FaltaDecisao(f"Qual é o pedido? Descreva na issue, antes dos critérios, {REAPLIQUE}")
    return itens


def conferir_comum(spec):
    if any(etiqueta["name"] == "wayfinder:map" for etiqueta in spec["labels"]):
        raise Recusa("A issue é um mapa. Peça a divisão na spec que saiu dele.")
    if spec.get("parent_issue_url") or "<!-- tarefa-da-spec:" in (spec.get("body") or ""):
        raise Recusa("A issue já é filha de outra, e a Fábrica não divide uma tarefa de novo.")


def conferir_do_mapa(cliente, spec):
    corpo = spec.get("body") or ""
    mapa = MARCA_DO_MAPA.search(corpo) or CABECA_DO_MAPA.match(corpo)
    if "## Decisões de implementação" not in corpo or not mapa:
        raise Recusa("A issue não tem o formato de spec de um mapa.")
    if pai := spec.get("parent_issue_url"):
        caminho = f"issues/{mapa[1]}"
        if pai != f"https://api.github.com/repos/{cliente.repositorio}/{caminho}" or not any(
            r["name"] == "wayfinder:map" for r in cliente.pedir("GET", caminho)["labels"]
        ):
            raise Recusa("A spec só pode ser filha do mapa de origem, não de outra spec.")


def conferir_forma(cliente, spec):
    if comum(spec):
        conferir_comum(spec)
    else:
        conferir_do_mapa(cliente, spec)
