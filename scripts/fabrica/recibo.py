import re

BOT = "github-actions[bot]"
MARCA = re.compile(
    r"<!-- fabrica:tentativa head=([0-9a-f]*) causa=(\S+) chave=(\S+) travada=(sim|nao) execucao=(\d+:\d+) -->"
)


def lidos(comentarios):
    for item in comentarios:
        marca = MARCA.fullmatch((item.get("body") or "").partition("\n")[0])
        if marca and (item.get("user") or {}).get("login") == BOT:
            yield marca.groups(), item["body"]


def perdoadas(cliente, numero):
    travadas = {}
    for (_, _, _, travada, execucao), _ in lidos(cliente.todas(f"issues/{numero}/comments")):
        travadas[execucao.partition(":")[0]] = travada == "sim"
    return {execucao for execucao, travada in travadas.items() if not travada}


def ensaiar(cliente, numero, chave, texto):
    marca = f"<!-- fabrica:destrava-ensaio {chave} -->"
    rota = f"issues/{numero}/comments"
    if not any((item.get("body") or "").partition("\n")[0] == marca for item in cliente.todas(rota)):
        cliente.pedir("POST", rota, {"body": f"{marca}\nEnsaio: nada mudou. {texto}"})
