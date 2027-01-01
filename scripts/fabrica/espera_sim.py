import re
from datetime import datetime, timedelta, timezone

from scripts.fabrica import estado, laco, rigor
from scripts.freios.github_api import ler_pr
from scripts.freios.registro_da_pr import sim_registrado

BOT = "github-actions[bot]"
SO_O_SIM, SIM_OU_COMMIT, RESPOSTA = "sim", "commit", "resposta"
MARCA = re.compile(r"<!-- fabrica:espera-sim ([0-9a-f]{40}) (\S+) (sim|commit|resposta) -->")
LIBERA = "o `Sim do dono` na revisão oficial deste commit; a Fábrica retira a etiqueta sozinha."


def marca(head, espera):
    return f"<!-- fabrica:espera-sim {head} {datetime.now(timezone.utc).isoformat()} {espera} -->"


def anotada(comentarios):
    do_robo = [item["body"] for item in comentarios if (item.get("user") or {}).get("login") == BOT and item["body"]]
    return next((achada for corpo in reversed(do_robo) if (achada := MARCA.search(corpo))), None)


def posta_pela_fabrica(etiquetas, comentarios, eventos):
    if estado.PESSOA not in etiquetas or estado.BLOQUEIO in etiquetas or not (achada := anotada(comentarios)):
        return None
    postas = [
        evento["created_at"]
        for evento in eventos
        if evento["event"] == "labeled" and evento["label"]["name"] == estado.PESSOA
    ]
    if not postas:
        return None
    distancia = abs(datetime.fromisoformat(postas[-1]) - datetime.fromisoformat(achada[2]))
    return achada if distancia <= timedelta(minutes=1) else None


def solta_no_conflito(achada):
    return bool(achada) and achada[3] == SIM_OU_COMMIT


def resolvida(achada, dados):
    if achada[3] == RESPOSTA:
        return achada[1] != dados["head"]
    if achada[3] == SIM_OU_COMMIT and achada[1] != dados["head"]:
        return True
    if laco.pergunta(dados) or rigor.pede_pessoa(dados["registros"], dados["head"], dados["arquivos"]):
        return False
    return any(sim_registrado(registro, dados["head"]) for registro in dados["registros"])


def soltar(cliente, pr, exigir):
    numero, etiquetas = pr["number"], {item["name"] for item in pr["labels"]}
    if estado.PESSOA not in etiquetas:
        return False
    conversa = cliente.todas(f"issues/{numero}/comments")
    achada = posta_pela_fabrica(etiquetas, conversa, cliente.todas(f"issues/{numero}/events"))
    if not achada or not resolvida(achada, ler_pr(cliente, numero)):
        return False
    estado.editar(exigir, "pr", numero)(False, estado.PESSOA)
    estado.registrar(exigir, numero, "Liberação", "o sim foi registrado ou o commit mudou")
    return True
