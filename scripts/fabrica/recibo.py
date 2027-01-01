import re
from datetime import datetime

BOT = "github-actions[bot]"
AGE = {"comenta": False, "ligada": True}
VOLTA = re.compile(r"(?m)^<!-- fabrica:volta (\S+) -->$")
MARCA = re.compile(
    r"<!-- fabrica:tentativa head=([0-9a-f]*) causa=(\S+) chave=(\S+) travada=(sim|nao) execucao=(\d+:\d+) -->"
)


def lidos(comentarios):
    for item in comentarios:
        marca = MARCA.fullmatch((item.get("body") or "").partition("\n")[0])
        if marca and (item.get("user") or {}).get("login") == BOT:
            yield marca.groups(), item["body"]


ESPERA, ENTROU, DESISTIU = "espera", "entrou", "desistiu"
DO_CONSERTO = re.compile(r"<!-- fabrica:conserto-(espera|entrou|desistiu) numero=([0-9]+) -->")


def marca_do_conserto(tipo, numero):
    return f"<!-- fabrica:conserto-{tipo} numero={numero} -->"


def do_conserto(comentarios):
    for _, corpo in lidos(comentarios):
        linhas = corpo.splitlines()
        if len(linhas) > 2 and (marca := DO_CONSERTO.fullmatch(linhas[2])):
            yield marca[1], int(marca[2])


def perdoadas(cliente, numero):
    travadas = {}
    for (_, _, _, travada, execucao), _ in lidos(cliente.todas(f"issues/{numero}/comments")):
        travadas[execucao.partition(":")[0]] = travada
    return {execucao for execucao, travada in travadas.items() if "nao" in travada}


def ensaiar(cliente, numero, chave, texto):
    marca = f"<!-- fabrica:destrava-ensaio {chave} -->"
    rota = f"issues/{numero}/comments"
    if not any((item.get("body") or "").partition("\n")[0] == marca for item in cliente.todas(rota)):
        cliente.pedir("POST", rota, {"body": f"{marca}\nEnsaio: nada mudou. {texto}"})


def volta_pendente(comentario, agora):
    volta = VOLTA.search(comentario["body"])
    return datetime.fromisoformat(volta[1]) > agora if volta else None


def em_espera(comentarios, agora):
    nossos = [item for item in comentarios if list(lidos([item]))]
    return bool(nossos) and volta_pendente(nossos[-1], agora) is True
