import json
import os
import sys

from scripts.fabrica import divisao, fila, porteiro
from scripts.fabrica.estado import ATIVA
from scripts.freios.de_fora import ler_lista
from scripts.freios.github_api import POR_PAGINA, QUEM_REGISTRA, Cliente, ErroDoGitHub

GERAL = "FABRICA_AGENTES"
ACOMPANHA = "fabrica:pedido"
MARCA = "<!-- fabrica:pedido "
ACEITO, NA_FILA, RECUSADO, CANCELADO = "aceito", "fila", "recusado", "cancelado"
TEXTOS = {
    ACEITO: "Aceito: este pedido tem a vaga deste repositório. Tirar a etiqueta antes do começo cancela.",
    NA_FILA: "Na fila: já há um pedido em andamento neste repositório. Este entra quando abrir vaga.",
    CANCELADO: "Cancelado antes do começo: a etiqueta saiu ou a issue foi fechada.",
}


def com_marca(cliente, marca, estado="open"):
    achadas, pagina = {}, 1
    while True:
        rota = f"issues?state={estado}&labels={marca}&per_page={POR_PAGINA}&page={pagina}"
        lote = cliente.pedir("GET", rota)
        achadas.update((um["number"], um) for um in lote if "pull_request" not in um)
        if len(lote) < POR_PAGINA:
            return achadas
        pagina += 1


def resposta(cliente, numero):
    for um in cliente.todas(f"issues/{numero}/comments"):
        if um.get("author_association") in QUEM_REGISTRA and (um.get("body") or "").startswith(MARCA):
            return um
    return None


def mensagem(estado, texto=""):
    return f"{MARCA}{estado} -->\n{texto or TEXTOS[estado]}"


def responder(cliente, numero, anterior, corpo):
    if not anterior:
        cliente.pedir("POST", f"issues/{numero}/comments", {"body": corpo})
    elif anterior["body"] != corpo:
        cliente.pedir("PATCH", f"issues/comments/{anterior['id']}", {"body": corpo})


def comecou(eventos):
    comecado = False
    for evento in eventos:
        if evento["event"] == "labeled" and evento["label"]["name"] in (fila.IMPLEMENTAR, ATIVA):
            comecado = evento["label"]["name"] == ATIVA
    return comecado


def encerrar(cliente, issue):
    numero = issue["number"]
    anterior = resposta(cliente, numero)
    andando = ATIVA in fila.etiquetas(issue)
    if anterior and not andando and not comecou(cliente.todas(f"issues/{numero}/events")):
        responder(cliente, numero, anterior, mensagem(CANCELADO))
    cliente.pedir("DELETE", f"issues/{numero}/labels/{ACOMPANHA}")


def escrita(cliente, pessoa):
    try:
        return divisao.escreve(cliente, pessoa)
    except ErroDoGitHub as erro:
        if "respondeu 404 " in str(erro):
            return False
        raise


def avaliar(cliente, issue):
    if parada := fila.etiquetas(issue) & fila.PARADAS:
        return None, "a issue está parada por " + ", ".join(sorted(parada))
    if not escrita(cliente, issue["user"]):
        return None, "quem abriu a issue não tem escrita no repositório"
    eventos = cliente.todas(f"issues/{issue['number']}/events")
    desde = fila.chegada(eventos, lambda pessoa: escrita(cliente, pessoa))
    return desde, "" if desde else "quem pôs a etiqueta não tem escrita no repositório"


def anotar(cliente, issue, anterior, corpo):
    if ACOMPANHA not in fila.etiquetas(issue):
        cliente.pedir("POST", f"issues/{issue['number']}/labels", {"labels": [ACOMPANHA]})
    responder(cliente, issue["number"], anterior, corpo)


def ordem(pedido):
    desde, numero, _, anterior = pedido
    ja_aceito = bool(anterior) and anterior["body"].startswith(f"{MARCA}{ACEITO} ")
    return not ja_aceito, desde, numero


def atender(cliente, vagas):
    pedidos = com_marca(cliente, fila.IMPLEMENTAR)
    for numero, issue in com_marca(cliente, ACOMPANHA, "all").items():
        if numero not in pedidos:
            encerrar(cliente, issue)
    comecadas = com_marca(cliente, ATIVA)
    validos = []
    for numero in sorted(pedidos.keys() - comecadas.keys()):
        desde, recusa = avaliar(cliente, pedidos[numero])
        anterior = resposta(cliente, numero)
        if recusa:
            anotar(cliente, pedidos[numero], anterior, mensagem(RECUSADO, f"Recusado: {recusa}."))
        else:
            validos.append((desde, numero, pedidos[numero], anterior))
    livres = vagas - len(comecadas)
    for posicao, (_, _, issue, anterior) in enumerate(sorted(validos, key=ordem)):
        estado = ACEITO if posicao < livres else NA_FILA
        anotar(cliente, issue, anterior, mensagem(estado))


def ligados(repos, variaveis):
    if variaveis.get(GERAL) != porteiro.LIGADA:
        return {}
    agentes = {slug: dados.get("agente") for slug, dados in repos.items()}
    return {slug: um for slug, um in agentes.items() if um and variaveis.get(um["botao"]) == porteiro.LIGADA}


def rodar(fabrica, repos, variaveis):
    falhas = 0
    for slug, agente in ligados(repos, variaveis).items():
        try:
            atender(fabrica.em(slug), agente["vagas"])
        except (ErroDoGitHub, OSError) as erro:
            falhas += 1
            print(f"::warning::{slug}: a ronda não terminou ({erro}); a próxima tenta de novo")
    return falhas


def main(ambiente):
    repos, variaveis = ler_lista()["repos"], json.loads(ambiente.get("VARIAVEIS") or "{}")
    if not ligados(repos, variaveis):
        print("Ronda: nenhum outro repositório ligado")
        return 0
    if not ambiente.get("FILA_PAT"):
        raise SystemExit("FACTORY_PAT é necessário para responder em outro repositório.")
    return 1 if rodar(Cliente({**ambiente, "GITHUB_TOKEN": ambiente["FILA_PAT"]}), repos, variaveis) else 0


if __name__ == "__main__":
    sys.exit(main(os.environ))
