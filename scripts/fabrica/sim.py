import json
import re

from scripts.fabrica import check_da_porta, porta
from scripts.fabrica.comum import PRONTA, Recusa, gh, saida, trocar_etiqueta

PEDIDO = re.compile(r"#?(\d{1,7})@([0-9a-f]{7,40})")
MAXIMO = 20
ESPERA_O_SIM = "Espera o sim do dono"
MEXE_NA_FABRICA = "Mexe na própria Fábrica: revisão manual e sim do dono"


def ler(texto):
    pedidos = texto.replace(",", " ").split()
    if not 1 <= len(pedidos) <= MAXIMO:
        raise Recusa(f"diga de 1 a {MAXIMO} PRs")
    achados = [PEDIDO.fullmatch(pedido) for pedido in pedidos]
    if None in achados:
        raise Recusa("cada PR vai como número@commit, por exemplo 71@bb913f48")
    return [(achado[1], achado[2]) for achado in achados]


def conferir(repo, principal, pedido):
    numero, inicio = pedido
    pr = gh(f"repos/{repo}/pulls/{numero}")
    head, origem = pr["head"]["sha"], ((pr["head"].get("repo") or {}).get("full_name") or "").lower()
    if pr["state"] != "open" or pr["base"]["ref"] != principal or origem != repo.lower():
        raise Recusa("não é uma PR aberta da casa para a branch principal")
    if not head.startswith(inicio):
        raise Recusa(f"o sim era para {inicio}, e a PR agora está em {head[:8]}")
    lido = check_da_porta.ultimos(repo, head).get(check_da_porta.NOME)
    corpo = porta.marca_do_corpo(pr["body"])
    if not lido:
        return head, corpo, False
    if lido["external_id"] != corpo or lido["output"]["title"] not in (ESPERA_O_SIM, MEXE_NA_FABRICA):
        raise Recusa(f"a Porta deste commit não espera o sim: {lido['output']['title']}")
    return head, corpo, lido["output"]["title"] == ESPERA_O_SIM


def aprovar(repo, numero, conferida):
    head, corpo, vai_para_a_fila = conferida
    check_da_porta.publicar(repo, head, corpo, (check_da_porta.VERDE, "O dono disse sim a este commit"))
    gh(
        f"repos/{repo}/issues/{numero}/comments",
        "--input",
        "-",
        entrada=json.dumps(
            {
                "body": f"O dono disse sim ao commit {head}. {'Vai para a fila de merge' if vai_para_a_fila else 'Falta juntar à mão'}. Um commit novo pede outro sim."
            }
        ),
    )
    if vai_para_a_fila:
        trocar_etiqueta(repo, numero, PRONTA)
    return [{"numero": numero, "head": head}] if vai_para_a_fila else []


def sim(ambiente):
    repo = ambiente["GITHUB_REPOSITORY"]
    if ambiente["QUEM"] != repo.split("/")[0] or ambiente["GITHUB_RUN_ATTEMPT"] != "1":
        raise Recusa("só o dono do repositório diz sim, e cada sim é um clique novo")
    aprovadas, recusadas = [], []
    for numero, inicio in ler(ambiente["PRS"]):
        try:
            aprovadas += aprovar(repo, numero, conferir(repo, ambiente["PRINCIPAL"], (numero, inicio)))
        except Recusa as erro:
            recusadas.append(f"#{numero}: {erro}")
    saida(ambiente, aprovadas=json.dumps(aprovadas))
    if recusadas:
        raise Recusa("; ".join(recusadas))
