import json
import os
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

from scripts.fabrica import divisao, entrada, estado, fila, porteiro, recibo, relato
from scripts.fabrica.entrega import Recusa
from scripts.freios.github_api import Cliente, ErroDoGitHub

MARCA = "<!-- fabrica:pergunta -->"
DA_PERGUNTA = re.compile(r"(?m)^Pergunta ao dono:[ \t]*(\S.*?)[ \t\r]*$")
DA_RECOMENDACAO = re.compile(r"(?m)^Recomendação:[ \t]*(\S.*?)[ \t\r]*$")
TRAVAS = {"do-not-merge", "agent:chief"}


def declaracao(dito):
    perguntas, recomendacoes = DA_PERGUNTA.findall(dito), DA_RECOMENDACAO.findall(dito)
    if len(perguntas) != len(recomendacoes) or not all(um.endswith("?") for um in perguntas):
        return []
    return list(zip(perguntas, recomendacoes, strict=True))


def texto(perguntas, url, fila_ligada):
    itens = "\n\n".join(f"**Pergunta:** {um}\n**Recomendação:** {outro}" for um, outro in perguntas)
    volta = (
        "a Fábrica recoloca a tarefa na fila em até 10 minutos."
        if fila_ligada == porteiro.LIGADA
        else "depois tire `needs-a-human` e ponha `agent:implement`: a fila está desligada."
    )
    return (
        f"{MARCA}\nO implementador parou antes de construir, porque falta uma decisão. Nada foi mudado.\n\n"
        f"{itens}\n\nResponda num comentário nesta issue; {volta} [Execução]({url})"
    )


def lidas(ambiente):
    try:
        return declaracao(relato.conferir(json.loads(ambiente.get("RELATO") or "")))
    except (Recusa, ValueError):
        return []


def levar(cliente, escrita, ambiente):
    perguntas = lidas(ambiente) if ambiente.get("JOB_STATUS") == "failure" else []
    if not perguntas:
        return False
    numero = int(ambiente["ISSUE_NUMBER"])
    issue = cliente.pedir("GET", f"issues/{numero}")
    if issue["state"] != "open" or divisao.FATIA.search(issue["body"] or ""):
        return False
    corpo = texto(perguntas, ambiente["RUN_URL"], ambiente.get("FABRICA_FILA"))
    cliente.pedir("POST", f"issues/{numero}/comments", {"body": corpo})
    marcas = {item["name"] for item in issue["labels"]}
    estado.via_api(escrita.pedir, numero, marcas, estado.PESSOA)
    return True


def ultima(comentarios):
    for item in reversed(comentarios):
        do_robo = (item.get("user") or {}).get("login") == recibo.BOT
        if do_robo and (item.get("body") or "").startswith(MARCA):
            return item
    return None


def de_pessoa(item, autorizada):
    corpo, autor = item.get("body") or "", item.get("user") or {}
    da_fabrica = entrada.AVISO in corpo or corpo.startswith("<!-- fabrica:")
    return not da_fabrica and autor.get("type") != "Bot" and autorizada(autor)


def posta_com_a_pergunta(eventos, feita):
    postas = [e["created_at"] for e in eventos if e["event"] == "labeled" and e["label"]["name"] == estado.PESSOA]
    if not postas:
        return False
    distancia = datetime.fromisoformat(postas[-1]) - datetime.fromisoformat(feita["created_at"])
    return abs(distancia) <= timedelta(minutes=2)


def respondida(cliente, issue, autorizada):
    marcas = {item["name"] for item in issue["labels"]}
    if "pull_request" in issue or marcas & (estado.ESTADOS | TRAVAS) - {fila.ESPERA} != {estado.PESSOA}:
        return False
    comentarios = cliente.todas(f"issues/{issue['number']}/comments")
    feita = ultima(comentarios)
    if not feita or not posta_com_a_pergunta(cliente.todas(f"issues/{issue['number']}/events"), feita):
        return False
    return any(de_pessoa(item, autorizada) for item in comentarios[comentarios.index(feita) :])


def paradas_com_o_dono(cliente):
    return cliente.pedir("GET", f"issues?state=open&labels={estado.PESSOA}&sort=updated&per_page=100")


def para_o_pedido(comentarios):
    feita = ultima(comentarios)
    if not feita:
        return ""
    return (
        "\n## Pergunta já feita ao dono\n\n"
        "A resposta está nos comentários acima; siga com ela.\n\n"
        f"{feita['body'].removeprefix(MARCA).strip()}\n"
    )


def soltar(cliente, escrita, autorizada):
    for issue in paradas_com_o_dono(cliente):
        try:
            if not respondida(cliente, issue, autorizada):
                continue
            fila.criar_etiqueta(escrita)
            rota = f"issues/{issue['number']}/labels"
            escrita.pedir("POST", rota, {"labels": [fila.ESPERA]})
            escrita.pedir("DELETE", f"{rota}/{estado.PESSOA}")
            print(f"#{issue['number']}: o dono respondeu; volta à fila")
        except (ErroDoGitHub, OSError, ValueError) as erro:
            print(f"::warning::#{issue['number']}: a resposta do dono não foi conferida: {erro}")


def soltar_do_ambiente(ambiente):
    cliente = Cliente(ambiente)
    escrita = Cliente({**ambiente, "GITHUB_TOKEN": ambiente["FILA_PAT"]})
    soltar(cliente, escrita, fila.pode_pedir(cliente))
    return 0


def main(ambiente):
    cliente = Cliente({**ambiente, "GITHUB_TOKEN": ambiente["BOT_TOKEN"]})
    escrita = Cliente({**ambiente, "GITHUB_TOKEN": ambiente["GH_TOKEN"]})
    if not levar(cliente, escrita, ambiente):
        return 1
    with Path(ambiente["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as saida:
        saida.write("levada=sim\n")
    return 0


if __name__ == "__main__":
    COMANDOS = {"levar": main, "soltar": soltar_do_ambiente}
    if len(sys.argv) != 2 or sys.argv[1] not in COMANDOS:
        sys.exit("uso: python3 -m scripts.fabrica.pergunta levar|soltar")
    sys.exit(COMANDOS[sys.argv[1]](dict(os.environ)))
