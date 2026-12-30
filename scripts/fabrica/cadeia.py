import os
import time

from scripts.fabrica import divisao
from scripts.fabrica.sintese_mapa import robo
from scripts.freios.github_api import Cliente

AVISO = "A cadeia mudou ou a escrita ainda não foi confirmada. Repita a execução."


def entrega(cliente, tarefa):
    if tarefa["state"] != "closed" or tarefa.get("state_reason") != "completed":
        return None
    limite = time.monotonic() + 60
    for pausa in (0, 1, 2, 4, 8, 15, 20):
        if pausa:
            if time.monotonic() + pausa >= limite:
                break
            time.sleep(pausa)
            atual = cliente.pedir("GET", f"issues/{tarefa['number']}")
            if any(atual[k] != tarefa[k] for k in ("state", "state_reason", "closed_at")) or time.monotonic() >= limite:
                break
        pr = divisao.prova_da_pr(cliente, tarefa)
        if pr:
            return pr if not pausa or time.monotonic() < limite else None
    return None


def pai(cliente, item):
    prefixo = f"https://api.github.com/repos/{cliente.repositorio}/issues/"
    url = item.get("parent_issue_url") or ""
    numero = url.removeprefix(prefixo)
    if not url.startswith(prefixo) or not numero.isdecimal():
        return None
    return cliente.pedir("GET", f"issues/{numero}")


def filhas(cliente, item):
    rota = f"issues/{item['number']}"
    lista = cliente.todas(rota + "/sub_issues")
    casa = f"https://api.github.com/repos/{cliente.repositorio}"
    if len(lista) != item["sub_issues_summary"]["total"] or len({f["number"] for f in lista}) != len(lista):
        raise RuntimeError(AVISO)
    atuais = []
    for filha in lista:
        if filha.get("repository_url") != casa or filha.get("parent_issue_url") != f"{casa}/{rota}":
            raise RuntimeError(AVISO)
        atual = cliente.pedir("GET", f"issues/{filha['number']}")
        conferir(atual, filha)
        atuais.append(atual)
    return atuais


def conferir(atual, anterior):
    for campo in ("number", "state", "state_reason", "closed_at", "parent_issue_url"):
        if atual.get(campo) != anterior.get(campo):
            raise RuntimeError(AVISO)


def mapa(item):
    return item and any(e["name"] == "wayfinder:map" for e in item["labels"])


def arvore(cliente, numero):
    alvo = cliente.pedir("GET", f"issues/{numero}")
    superior = pai(cliente, alvo)
    if not superior:
        if divisao.FATIA.search(alvo.get("body") or ""):
            raise RuntimeError(AVISO)
        return None
    raiz = superior if mapa(superior) else pai(cliente, superior)
    if not mapa(raiz) or not divisao.escreve(cliente, raiz["user"]):
        return None
    ramo = filhas(cliente, raiz)
    marca = f"<!-- spec-do-mapa:{raiz['number']} -->"
    specs = [f for f in ramo if (f.get("body") or "").rstrip().endswith(marca)]
    if len(specs) != 1 or not divisao.autoria(cliente, specs[0]):
        return None
    spec = specs[0]
    tarefas = filhas(cliente, spec)
    por_numero = {f["number"]: f for f in ramo + tarefas}
    if numero not in por_numero:
        raise RuntimeError(AVISO)
    conferir(por_numero[numero], alvo)
    if superior != raiz:
        conferir(spec, superior)
    marca = f"<!-- tarefa-da-spec:{spec['number']}:{divisao.versao(spec)}:1 -->"
    primeira = next((f for f in tarefas if (f.get("body") or "").rstrip().endswith(marca)), None)
    if not primeira or not divisao.livre(cliente, primeira["body"], primeira["number"]):
        return None
    return raiz, ramo, spec, tarefas


def recibo(cliente, item):
    marca = f"<!-- cadeia:{item['number']} -->\n"
    comentarios = cliente.todas(f"issues/{item['number']}/comments")
    provas = [c for c in comentarios if robo(c) and c["body"].startswith(marca)]
    if len(comentarios) != item["comments"] or len(provas) > 1:
        raise RuntimeError(AVISO)
    return provas[0] if provas else None


def ultimo_evento(cliente, item):
    eventos = cliente.todas(f"issues/{item['number']}/events")
    return next((e for e in reversed(eventos) if e["event"] in ("closed", "reopened")), {})


class Desatualizada(RuntimeError):
    pass


def encerrada(cliente, item, prova):
    if not prova or item.get("state_reason") != "completed":
        return False
    ultimo = ultimo_evento(cliente, item)
    autor = item.get("closed_by") or {}
    data = item.get("closed_at")
    if (
        ultimo.get("event") != "closed"
        or not autor.get("id")
        or autor["id"] != (ultimo.get("actor") or {}).get("id")
        or not data
        or data != ultimo.get("created_at")
        or not prova.get("created_at")
        or prova["created_at"] > data
    ):
        raise Desatualizada(AVISO)
    return robo({"user": autor})


def reaberta_por_pessoa(cliente, item):
    evento = ultimo_evento(cliente, item)
    if not evento and item.get("state_reason") != "reopened":
        return False
    if evento.get("event") != "reopened" or not evento.get("actor"):
        raise Desatualizada(AVISO)
    return not robo({"user": evento["actor"]})


def fechar(cliente, item, texto):
    rota = f"issues/{item['number']}"
    marca = f"<!-- cadeia:{item['number']} -->\n"
    corpo = marca + texto
    if reaberta_por_pessoa(cliente, item):
        return None
    anterior = recibo(cliente, item)
    if not anterior:
        return "POST", rota + "/comments", {"body": corpo}
    if anterior["body"] != corpo:
        return "PATCH", f"issues/comments/{anterior['id']}", {"body": corpo}
    return "PATCH", rota, {"state": "closed", "state_reason": "completed"}


def reabrir(cliente, *itens):
    for item in itens:
        n = item["number"]
        if item["state"] == "closed" and encerrada(cliente, item, recibo(cliente, item)):
            return "PATCH", f"issues/{n}", {"state": "open", "state_reason": "reopened"}
    return None


def proximo(cliente, dados):
    raiz, ramo, spec, tarefas = dados
    if any(t["state"] == "open" for t in tarefas):
        return reabrir(cliente, spec, raiz)
    if raiz["state"] == "closed" and any(f["state"] == "open" for f in ramo):
        return reabrir(cliente, raiz)
    links = []
    for tarefa in tarefas:
        pr = entrega(cliente, tarefa)
        if not pr:
            print(f"Sem confirmação de PR mesclada para #{tarefa['number']}.")
            return None
        links.append(f"#{tarefa['number']} pela PR #{pr['number']}")
    texto = "Entregas confirmadas: " + ", ".join(sorted(links)) + "."
    if spec["state"] == "open":
        return fechar(cliente, spec, texto)
    if raiz["state"] != "open" or any(f["state"] != "closed" for f in ramo):
        return None
    prova = recibo(cliente, spec)
    if not prova or prova["body"].split("\n", 1)[1] != texto or not encerrada(cliente, spec, prova):
        return None
    return fechar(cliente, raiz, f"Spec #{spec['number']} entregue. Todas as filhas do mapa foram encerradas.")


def continua(cliente, dados):
    raiz, ramo, spec, tarefas = dados
    return (
        filhas(cliente, spec) == tarefas
        and filhas(cliente, raiz) == ramo
        and cliente.pedir("GET", f"issues/{raiz['number']}") == raiz
    )


def confirmada(cliente, passo, resposta):
    _, rota, dados = passo
    if "body" in dados:
        atual = cliente.pedir("GET", f"issues/comments/{resposta['id']}")
        return atual["id"] == resposta["id"] and atual["body"] == dados["body"] and robo(atual)
    atual = cliente.pedir("GET", rota)
    if atual["state"] != dados["state"]:
        return False
    if atual["state"] == "closed":
        return encerrada(cliente, atual, recibo(cliente, atual))
    return atual.get("state_reason") == "reopened" and not reaberta_por_pessoa(cliente, atual)


def confirmar(cliente, passo, resposta):
    for _ in range(2):
        try:
            if confirmada(cliente, passo, resposta):
                return
        except Desatualizada:
            continue
    raise RuntimeError(AVISO)


def reconciliar(cliente, numero):
    feitos = []
    for _ in range(4):
        dados = arvore(cliente, numero)
        if not dados:
            return
        passo = proximo(cliente, dados)
        if not passo:
            return
        if passo in feitos or not continua(cliente, dados):
            raise RuntimeError(AVISO)
        confirmar(cliente, passo, cliente.pedir(*passo))
        feitos.append(passo)


if __name__ == "__main__":
    reconciliar(Cliente(os.environ), int(os.environ["ISSUE_NUMBER"]))
