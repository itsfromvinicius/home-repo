from scripts.fabrica import porteiro
from scripts.freios.registro_texto import linhas_que_valem, sem_caixa_nem_acento, valores_de

FALTA_SO_A_PROVA = "falta só a prova"
CAMPO = f"Entrega: {FALTA_SO_A_PROVA}"


def local_na_main(pr, repositorio):
    if not pr.get("merged_at") or (pr.get("base") or {}).get("ref") != "main":
        return False
    return all(((pr.get(lado) or {}).get("repo") or {}).get("full_name") == repositorio for lado in ("base", "head"))


def entregas(cliente, numero, eventos):
    for evento in eventos:
        if evento.get("event") != "cross-referenced":
            continue
        item = (evento.get("source") or {}).get("issue") or {}
        rota = f"pulls/{item.get('number')}"
        if (item.get("pull_request") or {}).get("url") != f"https://api.github.com/repos/{cliente.repositorio}/{rota}":
            continue
        pr = cliente.pedir("GET", rota)
        ramo = local_na_main(pr, cliente.repositorio) and pr["head"]["ref"].startswith(f"agent/issue-{numero}-")
        if ramo and porteiro.da_fabrica(pr, cliente.repositorio):
            yield pr


def declara_so_a_prova(corpo):
    valores = valores_de([linha.texto for linha in linhas_que_valem(corpo)], "Entrega")
    return [sem_caixa_nem_acento(valor) for valor in valores] == [sem_caixa_nem_acento(FALTA_SO_A_PROVA)]


def situacao(cliente, issue):
    casa = f"https://api.github.com/repos/{cliente.repositorio}"
    if issue["state"] != "open" or issue.get("repository_url") != casa:
        return None, ""
    eventos = cliente.todas(f"issues/{issue['number']}/timeline")
    prs = list(entregas(cliente, issue["number"], eventos))
    if not prs:
        return None, ""
    pr = max(prs, key=lambda item: item["merged_at"])
    if any(e.get("event") == "reopened" and e["created_at"] > pr["merged_at"] for e in eventos):
        return pr, "a issue foi reaberta depois da mescla"
    if not declara_so_a_prova(pr.get("body")):
        return pr, f"a PR não declara só `{CAMPO}`"
    return pr, ""


def so_falta_a_prova(cliente, issue):
    pr, motivo = situacao(cliente, issue)
    return pr is not None and not motivo


def solta(cliente, bloqueio):
    return bloqueio["state"] == "closed" or so_falta_a_prova(cliente, bloqueio)


def recusar(cliente, escrita, numero, recusa):
    marca = "<!-- fabrica:fila-recusa -->"
    texto = f"A fila não vai soltar este pedido sozinha.\n\nMotivo: {recusa.motivo}\n\nO que fazer: {recusa.saida}"
    rota = f"issues/{numero}/comments"
    corpos = [item.get("body") or "" for item in cliente.todas(rota)]
    if any(corpo.startswith(marca) and texto in corpo for corpo in corpos):
        return
    escrita.pedir("POST", rota, {"body": f"{marca}\n{texto} <!-- factory:status -->"})


def avisar(cliente, escrita, numero, bloqueios):
    for bloqueio in bloqueios:
        pr, motivo = situacao(cliente, bloqueio)
        if not motivo:
            continue
        marca = f"<!-- fabrica:espera-prova numero={bloqueio['number']} pr={pr['number']} -->"
        rota = f"issues/{numero}/comments"
        corpos = [item.get("body") or "" for item in cliente.todas(rota)]
        if any(corpo.startswith(marca) and motivo in corpo for corpo in corpos):
            continue
        texto = (
            f"Continua esperando o #{bloqueio['number']}: a PR #{pr['number']} entrou na main, mas {motivo}. "
            "Solta quando a issue fechar ou quando a entrega declarar que falta só a prova."
        )
        escrita.pedir("POST", rota, {"body": f"{marca}\n{texto} <!-- factory:status -->"})
