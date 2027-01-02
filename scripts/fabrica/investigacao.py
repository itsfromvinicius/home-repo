import re
from itertools import count
from urllib.parse import quote, unquote

from scripts.fabrica import diagnostico as d
from scripts.fabrica import estado, liberacao, porteiro

POR_PAGINA = 100
ETIQUETA = "fabrica:conserto"
PEDIR = "agent:implement"
MARCA = re.compile(r"<!-- fabrica:conserto chave=(\S*) causa=([a-z0-9-]+) -->")
PRECISAS = ("traceback: ", "teste-na-principal: ")
NOMES = {
    "check": "check que barra",
    "regra": "regra dos robôs",
    "conserto": "conserto com teste",
    "caminho": "caminho novo na Fábrica e em `docs/fabrica-mapa.md`",
    "maior": "problema maior",
    "dono": "decisão do dono",
}


def pede(achado):
    if achado.causa == d.DECISAO:
        return False
    return achado.travada or achado.causa in (d.DEFEITO, d.DESCONHECIDA)


def mecanica(chave):
    return chave if chave.startswith(PRECISAS) else ""


def e_conserto(cliente, parada):
    if ETIQUETA in parada.etiquetas:
        return True
    ramo = porteiro.RAMO.fullmatch(parada.ramo)
    if not ramo:
        return False
    issue = cliente.pedir("GET", f"issues/{ramo[1]}")
    return any(marca["name"] == ETIQUETA for marca in issue["labels"])


def com_etiqueta(cliente, etiqueta):
    rota = f"issues?state=all&labels={quote(etiqueta)}&per_page={POR_PAGINA}&page="
    for pagina in count(1):
        lote = cliente.pedir("GET", f"{rota}{pagina}")
        yield from lote
        if len(lote) < POR_PAGINA:
            return


def consertos(cliente, *, so_abertos=False):
    achados = []
    for issue in com_etiqueta(cliente, ETIQUETA):
        marca = MARCA.fullmatch((issue.get("body") or "").partition("\n")[0].strip())
        if marca and (issue["state"] == "open" or not so_abertos):
            achados.append((issue["number"], unquote(marca[1]), marca[2], issue["title"]))
    return achados


def iguais(cliente, chave, causa="", *, so_abertos=False):
    for numero, dela, outra, _ in consertos(cliente, so_abertos=so_abertos):
        if (mecanica(chave) and dela == chave) or (causa and outra == causa):
            yield numero


def a_caminho(cliente, chave, causa=""):
    abertos = iguais(cliente, chave, causa, so_abertos=True)
    return [n for n in abertos if not liberacao.so_falta_a_prova(cliente, cliente.pedir("GET", f"issues/{n}"))]


def lista(cliente):
    linhas = [f"- #{numero} `{causa}`: {titulo}" for numero, _, causa, titulo in consertos(cliente)]
    return "\n".join(linhas) or "Nenhum conserto aberto até agora."


def caso(achado, repetida):
    return (
        f"Modo: investigar\nCausa lida pelo código: {achado.causa}\nChave: {achado.chave}\n"
        f"Segunda vez da mesma falha: {'sim' if repetida else 'não'}\n"
    )


def cercado(texto):
    cerca = "~" * max([4, *(len(trecho) + 1 for trecho in re.findall("~+", texto))])
    return f"{cerca}\n{texto}\n{cerca}"


def corpo(laudo, chave, origem):
    marca = f"<!-- fabrica:conserto chave={quote(mecanica(chave))} causa={laudo['chave']} -->"
    destinos = "\n".join(f"- [ ] {NOMES[nome]}" for nome in laudo["destinos"])
    partes = [
        marca,
        f"Nasceu do diagnóstico automático da parada em #{origem}.",
        f"## Causa\n\n{laudo['causa']}\n\nProva: {laudo['prova']}",
        *([f"## Como reproduzir\n\n{cercado(laudo['comando'])}"] if "comando" in laudo else []),
        *([f"## Trecho do log\n\n{cercado(laudo['trecho'])}"] if "trecho" in laudo else []),
        f"## Conserto proposto, com teste\n\n{laudo['proximo']}",
        f"## Destinos\n\n{destinos}",
    ]
    if "maior" in laudo["destinos"]:
        partes.append(f"## Tamanho\n\n{laudo['tamanho']}")
    return "\n\n".join(partes)


def abrir(escrita, laudo, chave, origem):
    etiqueta = estado.BLOQUEIO if "maior" in laudo["destinos"] else PEDIR
    pedido = {"title": laudo["titulo"], "body": corpo(laudo, chave, origem), "labels": [ETIQUETA, etiqueta]}
    return escrita.pedir("POST", "issues", pedido)["number"]


def prevenir(contexto, parada, laudo):
    if e_conserto(contexto.cliente, parada):
        return None
    if numero := next(iguais(contexto.cliente, "", laudo["chave"]), None):
        return numero
    return abrir(contexto.escrita, laudo | {"proximo": laudo["prevencao"]}, "sem-commit", parada.numero)
