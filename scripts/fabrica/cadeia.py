import os
import re
import time

from scripts.fabrica import divisao
from scripts.freios.github_api import Cliente

FECHAMENTO = """
query($dono:String!, $repo:String!, $numero:Int!) {
  repository(owner:$dono, name:$repo) {
    issue(number:$numero) {
      timelineItems(last:1, itemTypes:[CLOSED_EVENT, REOPENED_EVENT]) {
        nodes { ... on ClosedEvent { createdAt closer { ... on PullRequest {
          number repository { nameWithOwner }
          closingIssuesReferences(first:100) { nodes { number repository { nameWithOwner } } }
        } } } }
      }
    }
  }
}
"""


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
        pr = prova_da_pr(cliente, tarefa)
        if pr:
            return pr if not pausa or time.monotonic() < limite else None
    return None


def prova_da_pr(cliente, tarefa):
    dono, repo = cliente.repositorio.split("/")
    numero = tarefa["number"]
    resposta = cliente.graphql(FECHAMENTO, dict(dono=dono, repo=repo, numero=numero))
    eventos = resposta["repository"]["issue"]["timelineItems"]["nodes"]
    if not eventos or not eventos[0].get("createdAt") or eventos[0]["createdAt"] != tarefa["closed_at"]:
        return None
    origem = eventos[0].get("closer")
    casa = {"nameWithOwner": cliente.repositorio}
    if not origem or origem.get("repository") != casa:
        return None
    if dict(number=numero, repository=casa) not in origem["closingIssuesReferences"]["nodes"]:
        return None
    pr = cliente.pedir("GET", f"pulls/{origem['number']}")
    url = re.escape(f"https://github.com/{cliente.repositorio}/issues/")
    if not re.search(rf"(?im)^closes (?:#|{url}){numero}\s*$", pr.get("body") or ""):
        return None
    if pr["number"] != origem["number"]:
        return None
    return divisao.pr_mesclada(cliente, tarefa, pr)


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
        return []
    if any(f.get("repository_url") != casa or f.get("parent_issue_url") != f"{casa}/{rota}" for f in lista):
        return []
    return lista


def mapa(item):
    return item and any(e["name"] == "wayfinder:map" for e in item["labels"])


def arvore(cliente, numero):
    alvo = cliente.pedir("GET", f"issues/{numero}")
    superior = pai(cliente, alvo)
    if not superior:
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
    if not tarefas or numero not in {f["number"] for f in ramo + tarefas}:
        return None
    marca = f"<!-- tarefa-da-spec:{spec['number']}:{divisao.versao(spec)}:1 -->"
    primeira = next((f for f in tarefas if (f.get("body") or "").rstrip().endswith(marca)), None)
    if not primeira:
        return None
    if not divisao.livre(cliente, primeira["body"], primeira["number"]):
        return None
    return raiz, ramo, spec, tarefas


def robo(usuario):
    return usuario and usuario.get("id") == 41898282 and usuario.get("login") == "github-actions[bot]"


def recibo(cliente, item, marca):
    comentarios = cliente.todas(f"issues/{item['number']}/comments")
    return next((c for c in comentarios if robo(c["user"]) and c["body"].startswith(marca)), None)


def encerrada(cliente, item):
    if item.get("state_reason") != "completed":
        return False
    eventos = cliente.todas(f"issues/{item['number']}/events")
    ultimo = next((e for e in reversed(eventos) if e["event"] in ("closed", "reopened")), {})
    return ultimo.get("event") == "closed" and robo(ultimo.get("actor"))


def fechar(cliente, item, texto):
    rota = f"issues/{item['number']}"
    marca = f"<!-- cadeia:{item['number']} -->\n"
    corpo = marca + texto
    anterior = recibo(cliente, item, marca)
    if not anterior:
        return "POST", rota + "/comments", {"body": corpo}
    if anterior["body"] != corpo:
        return "PATCH", f"issues/comments/{anterior['id']}", {"body": corpo}
    return "PATCH", rota, {"state": "closed", "state_reason": "completed"}


def reabrir(cliente, spec, raiz):
    for item in (spec, raiz):
        n = item["number"]
        if item["state"] == "closed" and recibo(cliente, item, f"<!-- cadeia:{n} -->\n") and encerrada(cliente, item):
            return "PATCH", f"issues/{n}", {"state": "open", "state_reason": "reopened"}
    return None


def proximo(cliente, dados):
    raiz, ramo, spec, tarefas = dados
    if any(t["state"] == "open" for t in tarefas):
        return reabrir(cliente, spec, raiz)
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
    prova = recibo(cliente, spec, f"<!-- cadeia:{spec['number']} -->\n")
    if not prova or prova["body"].split("\n", 1)[1] != texto or not encerrada(cliente, spec):
        return None
    return fechar(cliente, raiz, f"Spec #{spec['number']} entregue. Todas as filhas do mapa foram encerradas.")


def continua(cliente, dados):
    raiz, ramo, spec, tarefas = dados
    return (
        filhas(cliente, spec) == tarefas
        and filhas(cliente, raiz) == ramo
        and cliente.pedir("GET", f"issues/{raiz['number']}") == raiz
    )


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
            raise RuntimeError("A cadeia mudou ou a escrita ainda não foi confirmada. Repita a execução.")
        cliente.pedir(*passo)
        feitos.append(passo)


if __name__ == "__main__":
    reconciliar(Cliente(os.environ), int(os.environ["ISSUE_NUMBER"]))
