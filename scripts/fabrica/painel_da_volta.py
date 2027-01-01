import re

from scripts.fabrica import divisao
from scripts.fabrica.sintese_mapa import robo
from scripts.freios.registro_texto import linhas_do_corpo, trecho_da_secao, valores_de

PREFIXO_DA_TAREFA = re.compile(r"^#\d+ · \d+:\s*")
PREFIXO_DA_SPEC = re.compile(r"^(?:Spec|Especificação)\s*[:·]\s*", re.I)
CONFIRMACAO = re.compile(r"Confirmo a spec ([a-f0-9]{64})")


ISSUES = """query($dono:String!, $repo:String!, $depois:String) {
  repository(owner:$dono, name:$repo) {
    issues(first:100, after:$depois, orderBy:{field:CREATED_AT, direction:DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        number title body state stateReason closedAt
        author { __typename login ... on User { databaseId } ... on Bot { databaseId } }
      }
    }
  }
}
"""


def confiavel(cliente, item):
    return robo(item) or divisao.escreve(cliente, item.get("user"))


def como_no_rest(no):
    autor = no.get("author") or {}
    login = autor.get("login", "") + "[bot]" * (autor.get("__typename") == "Bot")
    return dict(
        number=no["number"],
        title=no["title"],
        body=no["body"],
        state=no["state"].lower(),
        state_reason=(no.get("stateReason") or "").lower(),
        closed_at=no.get("closedAt"),
        user=dict(login=login, id=autor.get("databaseId")),
    )


def issues(cliente):
    dono, repo = cliente.repositorio.split("/")
    depois = None
    while True:
        pagina = cliente.graphql(ISSUES, dict(dono=dono, repo=repo, depois=depois))["repository"]["issues"]
        yield from map(como_no_rest, pagina["nodes"])
        if not pagina["pageInfo"]["hasNextPage"]:
            return
        depois = pagina["pageInfo"]["endCursor"]


def tarefas_marcadas(cliente):
    achadas = {}
    for item in issues(cliente):
        marca = divisao.FATIA.search(item["body"] or "")
        if marca:
            achadas.setdefault(int(marca[1]), []).append((marca[2], item))
    return achadas


def confirmacoes(cliente, marcadas):
    dono = cliente.repositorio.split("/")[0].casefold()
    for numero, tarefas in marcadas.items():
        selos = {selo for selo, _ in tarefas}
        comentarios = cliente.todas(f"issues/{numero}/comments")
        for comentario in comentarios:
            achado = CONFIRMACAO.fullmatch((comentario.get("body") or "").strip())
            autor = (comentario.get("user") or {}).get("login", "")
            if achado and achado[1] in selos and autor.casefold() == dono:
                yield comentario["created_at"], numero, achado[1], comentarios


def pedido_atual(cliente):
    marcadas = tarefas_marcadas(cliente)
    for _, numero, selo, comentarios in sorted(confirmacoes(cliente, marcadas), key=lambda c: c[:2], reverse=True):
        tarefas = [item for marca, item in marcadas[numero] if marca == selo and confiavel(cliente, item)]
        if tarefas:
            return numero, selo, comentarios, sorted(tarefas, key=lambda t: t["number"])
    return None


def previstas(cliente, comentarios, selo):
    for comentario in comentarios:
        texto = comentario.get("body") or ""
        if texto.startswith(f"{divisao.FIM}{selo} -->") and confiavel(cliente, comentario):
            return {int(n) for n in re.findall(r"#(\d+)", texto)}
    return set()


def muda_da_pr(pr):
    secao = trecho_da_secao(linhas_do_corpo(pr.get("body")), "Para decidir") or []
    valores = valores_de([linha.texto for linha in secao if linha.vale], "Muda")
    return valores[0] if valores else None


def resumo(cliente):
    atual = pedido_atual(cliente)
    if not atual:
        return dict(pedido=None, entregas=[], tudo=False)
    numero, selo, comentarios, tarefas = atual
    entregas, prontas = [], set()
    for tarefa in tarefas:
        pr = divisao.prova_da_pr(cliente, tarefa) or divisao.entregue_pela_fabrica(cliente, tarefa)
        if pr:
            prontas.add(tarefa["number"])
            entregas.append(muda_da_pr(pr) or PREFIXO_DA_TAREFA.sub("", tarefa["title"]))
    todas = previstas(cliente, comentarios, selo)
    titulo = PREFIXO_DA_SPEC.sub("", cliente.pedir("GET", f"issues/{numero}")["title"])
    tudo = bool(todas) and todas <= prontas and len(prontas) == len(tarefas)
    return dict(pedido=titulo, entregas=entregas, tudo=tudo)
