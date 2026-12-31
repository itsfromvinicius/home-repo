import hashlib
import os
import re

from scripts.fabrica import entrada, estado, fila
from scripts.fabrica.contexto_mapa import contexto, rodape, rota_do_mapa, versao
from scripts.freios.github_api import Cliente, ErroDoGitHub

MAPA = "agent:map"
PESQUISA = "wayfinder:research"
PROTOTIPO = "wayfinder:prototype"
ENTREVISTA = "wayfinder:grilling"
RODADAS = "agent:grilling"
PEDIDOS = {PESQUISA: "agent:research", PROTOTIPO: "agent:prototype", "wayfinder:benchmark": "agent:benchmark"}
FECHAM = {tipo for tipo, pedido in PEDIDOS.items() if estado.CATALOGO[pedido]["fechaNoMapa"]}
RESERVAS = {*estado.ETAPAS, estado.ATIVA}
AVISO = "<!-- factory:mapa-dono -->"
NOMES = {PROTOTIPO: "o protótipo", ENTREVISTA: "a entrevista"}


def versao_de(conteudo):
    return hashlib.sha256(conteudo.encode()).hexdigest()[:16]


def autorizado(item):
    return item["state"] == "open" and {MAPA, "wayfinder:map"} <= fila.etiquetas(item)


def resultado(repo, n, comentarios, tipo=PESQUISA):
    arquivo = "prototipo.html" if tipo == PROTOTIPO else "ETAPA.md"
    fonte = f"https://github.com/{repo}/blob/etapa/{n}/{arquivo}"
    etapa = tipo.split(":")[1]
    fim_novo = rodape(etapa, fonte)
    padrao = re.compile(re.escape(fim_novo) + r"(?:\n\n<!-- mapa:([0-9a-f]{64}) -->)?\Z")
    antiga = f"https://github.com/{repo}/tree/etapa/{n} (ETAPA.md)."
    for c in comentarios:
        corpo = c["body"]
        if marca := padrao.search(corpo):
            resumo, selo = corpo[: marca.start()], marca[1]
        else:
            resumo, _, fim = corpo.partition("\n\n" + antiga)
            if "\n\nAprendizado: " not in fim:
                continue
            selo = None
        if resumo.strip():
            link = f"https://github.com/{repo}/issues/{n}#issuecomment-{c['id']}"
            return link, " ".join(resumo.split())[:240], selo
    return None


def decisao(corpo, resposta):
    link, resumo, _ = resposta
    titulos = list(re.finditer(r"(?im)^## Decisions so far[ \t]*\r?$", corpo))
    if len(titulos) != 1:
        return None
    [titulo] = titulos
    pos = titulo.end()
    secao = re.split(r"(?m)^#{1,2} ", corpo[pos:], maxsplit=1)[0]
    if re.search(re.escape(link) + r"(?!\d)", secao):
        return corpo
    return corpo[:pos] + f"\n\n- {resumo} [Resposta]({link})" + corpo[pos:]


def proximo(api, filha, autor):
    marcas = fila.etiquetas(filha)
    tipos = [m for m in marcas if m.startswith("wayfinder:")]
    if len(tipos) != 1 or filha["state"] != "open":
        return None
    [tipo] = tipos
    if tipo not in (*PEDIDOS, ENTREVISTA) or marcas & estado.PEDIDOS or estado.ATIVA in marcas:
        return None
    n = filha["number"]
    if filha["issue_dependencies_summary"]["blocked_by"] != 0 or not entrada.livre(api.repositorio, n):
        return None
    comentarios = api.todas(f"issues/{n}/comments")
    if len(comentarios) != filha["comments"]:
        raise ErroDoGitHub(f"Comentários incompletos na etapa #{n}")
    nossos = [c for c in comentarios if c["user"]["id"] == autor]
    if tipo == ENTREVISTA:
        return entrevistar(api, filha, nossos)
    return entregar(api, filha, comentarios, nossos)


def entregar(api, filha, comentarios, nossos):
    n = filha["number"]
    [tipo] = fila.etiquetas(filha) & PEDIDOS.keys()
    resposta = resultado(api.repositorio, n, nossos, tipo)
    if tipo in FECHAM and resposta:
        return "fechar", resposta
    if resposta:
        return avisar_uma_vez(tipo, nossos)
    if filha["assignees"] or fila.etiquetas(filha) & estado.ESTADOS or resultado(api.repositorio, n, comentarios, tipo):
        return None
    return reservar(api, n, PEDIDOS[tipo], nossos)


def avisar_uma_vez(tipo, nossos):
    return None if any(AVISO in c["body"] for c in nossos) else ("avisar", NOMES[tipo])


def perguntou(comentarios):
    return any(estado.MARCA_DE_RODADA.match(c["body"]) for c in comentarios)


def entrevistar(api, filha, nossos):
    if perguntou(nossos):
        return avisar_uma_vez(ENTREVISTA, nossos)
    if filha["assignees"] or fila.etiquetas(filha) & (estado.ESTADOS | {RODADAS}):
        return None
    return reservar(api, filha["number"], RODADAS, nossos)


def reservar(api, n, pedido, nossos):
    if entrada.entregue(api.repositorio, n) or any(entrada.AVISO in c["body"] for c in nossos):
        return None
    eventos = api.todas(f"issues/{n}/events")
    if any(e["event"] == "labeled" and e["label"]["name"] in RESERVAS | {RODADAS} for e in eventos):
        return None
    return "reservar", pedido


def concluir(n, publicado, esperado):
    api = Cliente(os.environ)
    confere = publicado and publicado.get("body") == esperado and publicado.get("id")
    tipo = os.environ["ETAPA"].replace("agent:", "wayfinder:")
    resposta = resultado(api.repositorio, n, [publicado], tipo) if confere else None
    if not resposta:
        return "resposta incompleta, confira o resumo e o link"
    filha = api.pedir("GET", f"issues/{n}")
    marcas = fila.etiquetas(filha)
    if not marcas & FECHAM or estado.ATIVA not in marcas or estado.etapa_do_tipo(marcas) != os.environ["ETAPA"]:
        return "a reserva ou o tipo do pedido mudou"
    if not (pai := rota_do_mapa(api.repositorio, filha)):
        return "o vínculo com o mapa mudou"
    return fechar(api, api.pedir("GET", pai), filha, resposta)


def pode_fechar(mapa, filha):
    marcas = fila.etiquetas(filha)
    return autorizado(mapa) or estado.ATIVA in marcas or {ENTREVISTA, RODADAS} <= marcas


def fechar(api, mapa, filha, recibo):
    pai, rota = f"issues/{mapa['number']}", f"issues/{filha['number']}"
    if (
        filha["state"] != "open"
        or api.pedir("GET", rota) != filha
        or not entrada.livre(api.repositorio, filha["number"])
    ):
        return "o ticket ou as dependências mudaram"
    if any(e["event"] == "reopened" for e in api.todas(rota + "/events")):
        return "ticket reaberto, confira a resposta à mão"
    atual = api.pedir("GET", pai)
    if (
        atual["state"] != "open"
        or "wayfinder:map" not in fila.etiquetas(atual)
        or not pode_fechar(atual, filha)
        or atual["url"] != filha.get("parent_issue_url")
        or atual["body"] != mapa["body"]
    ):
        return "o mapa mudou, confira a resposta"
    novo = decisao(atual["body"] or "", recibo)
    if not novo:
        return "o mapa precisa de uma única seção ## Decisions so far"
    if novo != atual["body"]:
        if recibo[2] and recibo[2] != versao(contexto(atual)):
            return "o mapa mudou desde a pesquisa, confira a resposta"
        api.pedir("PATCH", pai, {"body": novo})
        mapa["body"] = novo
    if api.pedir("GET", pai)["body"] != novo or api.pedir("GET", rota) != filha:
        return "o mapa ou o ticket mudou após o registro"
    api.pedir("PATCH", rota, {"state": "closed", "state_reason": "completed"})
    return None


def aplicar(api, mapa, filha, acao):
    tipo, dado = acao
    if tipo == "fechar":
        return fechar(api, mapa, filha, dado) is None
    pai, rota = f"issues/{mapa['number']}", f"issues/{filha['number']}"
    if api.pedir("GET", rota) != filha or not entrada.livre(api.repositorio, filha["number"]):
        return False
    atual = api.pedir("GET", pai)
    if not autorizado(atual) or atual["body"] != mapa["body"]:
        return False
    if tipo == "reservar":
        api.pedir("POST", rota + "/labels", {"labels": [dado]})
    elif tipo == "avisar":
        dono = api.repositorio.split("/")[0]
        api.pedir("POST", rota + "/comments", {"body": f"@{dono}, {dado} aguarda sua resposta.\n\n{AVISO}"})
    return True


def planos(api, mapas, autor):
    for mapa in mapas.values():
        if not autorizado(mapa):
            continue
        filhas = api.todas(f"issues/{mapa['number']}/sub_issues")
        if len(filhas) != mapa["sub_issues_summary"]["total"]:
            raise ErroDoGitHub(f"Lista de filhas incompleta no mapa #{mapa['number']}")
        for item in filhas:
            if item["state"] != "open" or item["repository_url"] != mapa["repository_url"]:
                continue
            filha = api.pedir("GET", f"issues/{item['number']}")
            if filha.get("parent_issue_url") == mapa["url"] and (acao := proximo(api, filha, autor)):
                yield mapa, filha, acao


def gerando_primeira_rodada(api, autor):
    return {
        n
        for n, item in fila.issues_com(api, RODADAS).items()
        if estado.BLOQUEIO not in fila.etiquetas(item)
        and not perguntou(c for c in api.todas(f"issues/{n}/comments") if c["user"]["id"] == autor)
    }


def andar(env):
    if env.get("FABRICA_AGENTES") != "ligada" or env.get("FABRICA_MAPA") != "ligada":
        return
    api = Cliente(env)
    mapas = fila.issues_com(api, MAPA)
    if not mapas:
        return
    autor = entrada.gh("user")["id"]
    ocupadas = {n for marca in RESERVAS for n in fila.issues_com(api, marca)} | gerando_primeira_rodada(api, autor)
    vagas = int(env.get("FABRICA_MAPA_VAGAS") or 2) - len(ocupadas)
    if vagas <= 0:
        return
    for mapa, filha, acao in list(planos(api, mapas, autor)):
        reserva = acao[0] == "reservar"
        if reserva and not vagas:
            continue
        if aplicar(api, mapa, filha, acao) and reserva:
            vagas -= 1


if __name__ == "__main__":
    andar(os.environ)
