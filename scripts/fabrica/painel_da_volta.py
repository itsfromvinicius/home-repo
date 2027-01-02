import re
from urllib.parse import urlsplit

from scripts.fabrica import divisao, motivos_da_volta
from scripts.fabrica.sintese_mapa import robo
from scripts.freios.github_api import corpos_em_ordem
from scripts.freios.registro_texto import linhas_do_corpo, linhas_que_valem, trecho_da_secao, valores_de
from scripts.freios.sim_no_pedido import a_volta_escrita, decide_a_mescla, nomes_de, pareceres_do_head

PREFIXO_DA_SPEC = re.compile(r"^(?:Spec|Especificação)\s*[:·]\s*", re.I)
CONFIRMACAO = re.compile(r"Confirmo a spec ([a-f0-9]{64})")
LINHA_TESTAR = re.compile(r"^\s*(?:[-*]\s+)?(?:\*\*)?Testar(?:\*\*)?:(?:\*\*)?(.*\S)\s*$", re.I)
IMAGEM = re.compile(r"!\[(?P<nome>[^\]]*)\]\((?P<endereco>[^)\s]+)[^)]*\)|(?P<marca><img\s[^>]*>)", re.I)
ATRIBUTO = re.compile(r'\b(src|alt)="([^"]*)"')


ISSUES = """query($dono:String!, $repo:String!, $depois:String) {
  repository(owner:$dono, name:$repo) {
    issues(first:100, after:$depois, orderBy:{field:CREATED_AT, direction:DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        number title body state stateReason closedAt
        author { __typename login ... on User { databaseId } ... on Bot { databaseId } }
        labels(first:30) { nodes { name } }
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
        labels=(no.get("labels") or {}).get("nodes", []),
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


def caminho_ou_https(destino):
    if not destino.isascii() or not destino.isprintable() or " " in destino or "\\" in destino:
        return False
    if destino.startswith("/"):
        return not destino.startswith("//")
    try:
        partes = urlsplit(destino)
        return partes.scheme == "https" and bool(partes.hostname) and "@" not in partes.netloc and partes.port != 0
    except ValueError:
        return False


def teste_da_pr(pr):
    secao = trecho_da_secao(linhas_do_corpo(pr.get("body")), "Summary") or []
    achadas = [LINHA_TESTAR.match(linha.crua) for linha in secao if linha.vale]
    destinos = {achada[1].strip().strip("`<>") for achada in achadas if achada}
    if not destinos:
        return None, False
    destino = destinos.pop()
    if destinos or not caminho_ou_https(destino):
        return None, True
    return destino, False


def do_github(endereco):
    if not caminho_ou_https(endereco) or endereco.startswith("/"):
        return False
    casa = urlsplit(endereco).hostname
    return casa == "github.com" or casa.endswith(".githubusercontent.com")


def imagens_da_pr(pr):
    secao = trecho_da_secao(linhas_do_corpo(pr.get("body")), "Evidence") or []
    texto = "\n".join(linha.crua for linha in secao if linha.vale)
    achadas = []
    for imagem in IMAGEM.finditer(texto):
        if imagem["endereco"]:
            nome, endereco = imagem["nome"], imagem["endereco"]
        else:
            campos = dict(ATRIBUTO.findall(imagem["marca"]))
            nome, endereco = campos.get("alt", ""), campos.get("src", "")
        if do_github(endereco):
            achadas.append(dict(nome=nome, endereco=endereco))
    return achadas


def aviso_da_entrada(pr, arquivos=(), registros=()):
    linhas = [linha.texto for linha in linhas_que_valem(pr.get("body"))]
    pareceres = pareceres_do_head(registros, (pr.get("head") or {}).get("sha", ""))
    portas = [valor for textos in (linhas, *pareceres) for valor in valores_de(textos, "Door")]
    if any(valor.casefold() == "one-way" for valor in portas):
        entrou = "Entrou sem volta."
    elif any(map(decide_a_mescla, nomes_de(arquivos))):
        entrou = "Mudou o que decide a entrada na main."
    else:
        return None
    return f"{entrou} Como desfazer: {a_volta_escrita(linhas).rstrip('.') or 'a PR não diz'}."


def entrega_de(tarefa, pr, arquivos=(), registros=()):
    testar, recusado = teste_da_pr(pr)
    aviso = aviso_da_entrada(pr, arquivos, registros)
    return dict(
        **({"aviso": aviso} if aviso else {}),
        pr=pr["number"],
        tarefa=tarefa["number"],
        nome=muda_da_pr(pr) or motivos_da_volta.nome_da(tarefa),
        testar=testar,
        recusado=recusado,
        imagens=[] if testar else imagens_da_pr(pr),
    )


def nao_terminou(cliente, tarefa):
    frase, precisa = motivos_da_volta.motivo(cliente, tarefa)
    return dict(nome=motivos_da_volta.nome_da(tarefa), motivo=frase, precisa=precisa)


def resumo(cliente):
    atual = pedido_atual(cliente)
    if not atual:
        return dict(pedido=None, entregas=[], abertas=[], tudo=False)
    numero, selo, comentarios, tarefas = atual
    todas = previstas(cliente, comentarios, selo)
    sumidas = sorted(todas - {tarefa["number"] for tarefa in tarefas})
    entregas, abertas = [], []
    for tarefa in tarefas:
        pr = divisao.prova_da_pr(cliente, tarefa) or divisao.entregue_pela_fabrica(cliente, tarefa)
        if pr:
            arquivos, revisoes = (cliente.todas(f"pulls/{pr['number']}/{lista}") for lista in ("files", "reviews"))
            entregas.append(entrega_de(tarefa, pr, arquivos, corpos_em_ordem(revisoes)))
        else:
            abertas.append(nao_terminou(cliente, tarefa))
    sumida = dict(nome="Tarefa que saiu da lista", motivo=motivos_da_volta.DESCONHECIDO, precisa=False)
    abertas += [sumida] * len(sumidas)
    if not todas:
        divisao_aberta = "A divisão em tarefas ainda não terminou."
        abertas.append(dict(nome="Divisão do pedido", motivo=divisao_aberta, precisa=False))
    titulo = PREFIXO_DA_SPEC.sub("", cliente.pedir("GET", f"issues/{numero}")["title"])
    return dict(pedido=titulo, entregas=entregas, abertas=abertas, tudo=not abertas)
