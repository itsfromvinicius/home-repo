import re
from datetime import datetime

BOT = "github-actions[bot]"
AGE = {"comenta": False, "ligada": True}
VOLTA = re.compile(r"(?m)^<!-- fabrica:volta (\S+) -->$")
FLUXO = re.compile(r"\A<!-- fabrica:fluxo-espera-sim ([0-9a-f]{40}) ([0-9a-f]{40}) (\d+) -->")
MARCA = re.compile(
    r"<!-- fabrica:tentativa head=([0-9a-f]*) causa=(\S+) chave=(\S+) travada=(sim|nao) execucao=(\d+:\d+) -->"
)


def lidos(comentarios):
    for item in comentarios:
        marca = MARCA.fullmatch((item.get("body") or "").partition("\n")[0])
        if marca and (item.get("user") or {}).get("login") == BOT:
            yield marca.groups(), item["body"]


def perdoadas(cliente, numero):
    comentarios, travadas = cliente.todas(f"issues/{numero}/comments"), {}
    for (_, _, _, travada, execucao), _ in lidos(comentarios):
        travadas[execucao.partition(":")[0]] = travada
    guardadas = {achada[3] for achada in esperam_sim_do_fluxo(comentarios)}
    return guardadas | {execucao for execucao, travada in travadas.items() if "nao" in travada}


def esperam_sim_do_fluxo(comentarios):
    do_robo = (item for item in comentarios if (item.get("user") or {}).get("login") == BOT)
    return [achada for item in do_robo if (achada := FLUXO.match(item.get("body") or ""))]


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
