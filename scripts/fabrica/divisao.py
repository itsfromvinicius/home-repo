import json
import re
import threading
from datetime import datetime, timedelta
from typing import NamedTuple

from scripts.fabrica.liberacao import entregas, local_na_main, so_falta_a_prova, solta
from scripts.fabrica.sintese_mapa import exigir, robo
from scripts.fabrica.agente import PERMISSOES
from scripts.fabrica.entrega import Recusa, exigir_sem_segredo
from scripts.fabrica.escopo_spec import comum, confirmacao, conferir, conferir_forma, historias, origem, versao
from scripts.fabrica.escopo_spec import pedir_confirmacao
from scripts.fabrica.issue_comum import FaltaDecisao

ETIQUETA = "agent:implement-spec"
PLANO = "<!-- plano-da-spec:"
FIM = "<!-- tarefas-prontas:"
FATIA = re.compile(r"<!-- tarefa-da-spec:(\d+):([a-f0-9]{64}):(\d+) -->")
PUBLICACAO = threading.Lock()


def escreve(cliente, usuario):
    if not usuario or not usuario.get("id"):
        return False
    dado = cliente.pedir("GET", f"collaborators/{usuario['login']}/permission")
    return dado["permission"] in PERMISSOES and (dado.get("user") or {}).get("id") == usuario["id"]


def registro(comentarios, prefixo):
    return next((c["body"] for c in comentarios if c["body"].startswith(prefixo)), None)


def marca_da_tarefa(numero, selo, indice):
    return f"<!-- tarefa-da-spec:{numero}:{selo}:{indice} -->"


def autoria(cliente, spec):
    usuario = spec["user"]
    if comum(spec):
        dono = cliente.repositorio.split("/")[0].casefold()
        return robo(spec) or (usuario.get("login", "").casefold() == dono and escreve(cliente, usuario))
    if usuario.get("login") != "github-actions[bot]":
        return escreve(cliente, usuario)
    corpo = spec.get("body") or ""
    marca = re.search(r"<!-- spec-do-mapa:(\d+) -->\s*\Z", corpo)
    if not robo(spec) or not marca or corpo.count("<!-- spec-do-mapa:") != 1:
        return False
    link = f"https://github.com/{cliente.repositorio}/issues/{marca[1]}"
    return corpo.startswith("Saiu do mapa [") and corpo.splitlines()[0].endswith(f"]({link}).")


HISTORICO = """
query($dono:String!, $repo:String!, $numero:Int!, $ids:[ID!]!) {
  nodes(ids:$ids) { ... on IssueComment { id lastEditedAt } }
  repository(owner:$dono, name:$repo) {
    issue(number:$numero) {
      createdAt lastEditedAt
      timelineItems(last:1, itemTypes:[RENAMED_TITLE_EVENT]) {
        nodes { ... on RenamedTitleEvent { createdAt } }
      }
    }
  }
}
"""


def vigentes(cliente, spec, comentarios):
    dono, repo = cliente.repositorio.split("/")
    frase = confirmacao(spec)
    candidatos = [c for c in comentarios if c.get("node_id") and c["body"].strip() == frase]
    ids = [c["node_id"] for c in candidatos]
    dados = cliente.graphql(HISTORICO, {"dono": dono, "repo": repo, "numero": spec["number"], "ids": ids})
    originais = {n["id"] for n in dados["nodes"] if n and n["lastEditedAt"] is None}
    item = dados["repository"]["issue"]
    datas = [item["createdAt"], item["lastEditedAt"] or ""]
    datas.extend(e["createdAt"] for e in item["timelineItems"]["nodes"])
    inicio = max(datas)
    return [
        c
        for c in candidatos
        if c["node_id"] in originais and c.get("created_at", "") > inicio and c["created_at"] == c.get("updated_at")
    ]


def ler(cliente, numero, selo, autor):
    rota = f"issues/{numero}"
    comentarios = cliente.todas(rota + "/comments")
    spec = cliente.pedir("GET", rota)
    if not escreve(cliente, autor) or not autoria(cliente, spec):
        raise Recusa(
            "Só divido issue comum escrita pelo dono ou pela conta da Fábrica, a pedido de quem tem escrita."
            if comum(spec)
            else "Só quem tem escrita pode pedir a divisão de uma spec da casa."
        )
    if versao(spec) != selo or not any(r["name"] == ETIQUETA for r in spec["labels"]):
        raise Recusa("O pedido mudou. Pode conferir a versão e etiquetar de novo?")
    corpo = spec.get("body") or ""
    conferir_forma(cliente, spec)
    historias(spec)
    exigir_sem_segredo("spec", spec["title"] + "\n" + spec["body"])
    try:
        fonte = origem(cliente.repositorio, spec, vigentes(cliente, spec, comentarios))
    except Recusa as erro:
        falta = FaltaDecisao if comum(spec) else Recusa
        raise falta(pedir_confirmacao(spec, ETIQUETA)) from erro
    perguntas = exigir(corpo, comentarios)
    confiaveis = [c for c in comentarios if c is perguntas or escreve(cliente, c.get("user"))]
    return spec, confiaveis, fonte


def plano_salvo(comentarios, selo):
    texto = registro(comentarios, PLANO)
    if texto is None:
        return None
    if not texto.startswith(f"{PLANO}{selo} -->\n"):
        raise FaltaDecisao("Já há uma divisão de outra versão. Como conciliar as tarefas existentes?")
    try:
        return json.loads(texto.split("\n")[1].removeprefix("<!-- ").removesuffix(" -->"))
    except ValueError as erro:
        raise Recusa("O plano salvo foi alterado. Pode conferir?") from erro


def issues(cliente, ordem=""):
    pagina = 1
    while True:
        lote = cliente.pedir("GET", f"issues?state=all{ordem}&per_page=100&page={pagina}")
        yield from lote
        if len(lote) < 100:
            return
        pagina += 1


def existentes(cliente, numero, ordem=""):
    achadas = {}
    for item in issues(cliente, ordem):
        marca = FATIA.search(item.get("body") or "")
        if "pull_request" in item:
            continue
        if (item.get("title") or "").startswith(f"#{numero} · ") and not marca:
            raise Recusa("Uma possível tarefa perdeu a marca. Confira a criação antes de repetir.")
        if not marca or int(marca[1]) != numero or not escreve(cliente, item["user"]):
            continue
        indice = int(marca[3])
        if indice in achadas:
            raise Recusa("Duas tarefas têm a mesma marca. Pode conferir?")
        achadas[indice] = item
    return achadas


def tarefa(confirmada, indice, fatia, anteriores):
    spec, fonte = confirmada
    numero = spec["number"]
    titulo = f"#{numero} · {indice}: {fatia['titulo']}"
    deps = ", ".join(f"#{anteriores[n]['number']}" for n in fatia["depende"]) or "Nenhuma."
    criterios = "\n".join(f"- [ ] {c}" for c in fatia["criterios"])
    refs = ", ".join(map(str, fatia["historias"])) or "preparação técnica"
    itens = "Critérios" if comum(spec) else "Histórias"
    corpo = (
        f"## Pai\n\n{spec['title']} #{numero} · {itens}: {refs}\n\n{fonte}\n\n"
        f"## O que construir\n\n{fatia['entrega']}\n\n## Critérios de aceite\n\n{criterios}\n\n"
        f"## Bloqueado por\n\n{deps}\n\n{marca_da_tarefa(numero, versao(spec), indice)}"
    )
    exigir_sem_segredo("tarefa", titulo + "\n" + corpo)
    if len(corpo) > 65536:
        raise Recusa("A tarefa não cabe numa issue. Pode reduzir a spec?")
    return {"title": titulo, "body": corpo}


def lista(plano, selo, fonte):
    dados = json.dumps(plano, ensure_ascii=False, separators=(",", ":"))
    linhas = [f"{PLANO}{selo} -->\n<!-- {dados} -->\n\n{fonte}\n"]
    for i, t in enumerate(plano, 1):
        deps = ", ".join(map(str, t["depende"])) or "nenhuma"
        linhas.append(f"{i}. **{t['titulo']}** · Bloqueado por: {deps}. {t['entrega']}")
    texto = "\n".join(linhas)
    if len(texto) > 65536:
        raise Recusa("O plano não cabe numa issue. Pode reduzir a divisão?")
    return texto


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


def mesmo_fechamento(data, evento, recibo=None):
    try:
        fechamento = datetime.fromisoformat(data)
        atraso = datetime.fromisoformat(evento) - fechamento
        if recibo is not None and datetime.fromisoformat(recibo.get("created_at")) > fechamento:
            return False
    except (TypeError, ValueError):
        return False
    return fechamento.tzinfo is not None and timedelta(0) <= atraso <= timedelta(seconds=5)


def concluida(tarefa):
    return tarefa["state"] == "closed" and tarefa.get("state_reason") == "completed"


def prova_da_pr(cliente, tarefa):
    if not concluida(tarefa):
        return None
    dono, repo = cliente.repositorio.split("/")
    numero = tarefa["number"]
    resposta = cliente.graphql(FECHAMENTO, dict(dono=dono, repo=repo, numero=numero))
    eventos = resposta["repository"]["issue"]["timelineItems"]["nodes"]
    if not eventos or not mesmo_fechamento(tarefa.get("closed_at"), eventos[0].get("createdAt")):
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
    return pr if local_na_main(pr, cliente.repositorio) else None


def entregue_pela_fabrica(cliente, tarefa):
    if not concluida(tarefa):
        return None
    numero = tarefa["number"]
    return next(entregas(cliente, numero, cliente.todas(f"issues/{numero}/timeline")), None)


DIVIDIR_DE_NOVO = "Feche as tarefas desta divisão e divida uma spec nova. Restaurar o texto não recupera a confirmação."


class Impedimento(NamedTuple):
    motivo: str
    saida: str = ""


def avulsa(cliente, numero, bloqueios=None):
    return impedimento_avulsa(cliente, numero, bloqueios) is None


def impedimento_avulsa(cliente, numero, bloqueios):
    item = cliente.pedir("GET", f"issues/{numero}")
    if re.match(r"^#\d+ · \d+:", item.get("title") or ""):
        saida = "Troque o título para não começar por `#N · M:`. Se é tarefa de uma spec, refaça a divisão."
        return Impedimento("o título é reservado às tarefas de uma spec e não há registro de tarefa", saida)
    url = item.get("parent_issue_url")
    if not url:
        return None
    prefixo = f"https://api.github.com/repos/{cliente.repositorio}/issues/"
    if not url.startswith(prefixo) or not url[len(prefixo) :].isdigit():
        return Impedimento("vínculo inválido: a issue pai é de fora deste repositório", "Desfaça o vínculo.")
    pai = url[len(prefixo) :]
    if registro(cliente.todas(f"issues/{pai}/comments"), PLANO):
        motivo = f"vínculo inválido: é sub-issue da spec #{pai}, já dividida, sem a marca de tarefa"
        return Impedimento(motivo, f"Desfaça o vínculo de sub-issue com #{pai}.")
    if bloqueios is None:
        bloqueios = cliente.todas(f"issues/{numero}/dependencies/blocked_by")
    if all(solta(cliente, b) for b in bloqueios):
        return None
    return Impedimento("espera dependência aberta")


def recibo(selo, ids):
    links = ", ".join(f"#{n}" for n in ids)
    return f"{FIM}{selo} -->\nTarefas: {links}. Nenhuma construção iniciada."


def filhas_incompletas(item, lista):
    return len(lista) != item["sub_issues_summary"]["total"] or len({f["number"] for f in lista}) != len(lista)


def validar_filhas(cliente, confirmada, plano, ids):
    spec, fonte = confirmada
    filhas = cliente.todas(f"issues/{spec['number']}/sub_issues")
    por_numero = {f["number"]: f for f in filhas}
    if len(ids) != len(plano) or len(filhas) != len(plano) or set(ids) != set(por_numero):
        raise Recusa("A lista de filhas não corresponde ao plano. Confira os vínculos.")
    tarefas = {i: por_numero[n] for i, n in enumerate(ids, 1)}
    for i, fatia in enumerate(plano, 1):
        atual = tarefas[i]
        dados = tarefa((spec, fonte), i, fatia, tarefas)
        if any(atual[k] != v for k, v in dados.items()):
            raise Recusa("Uma tarefa mudou. Confira a entrega antes de continuar.")
        deps = cliente.todas(f"issues/{atual['number']}/dependencies/blocked_by")
        if {d["id"] for d in deps} != {tarefas[n]["id"] for n in fatia["depende"]}:
            raise Recusa("As dependências não correspondem ao plano. Confira os bloqueios.")


def validar_fim(cliente, confirmada, plano, fim):
    ids = [int(n) for n in re.findall(r"#(\d+)", fim)]
    if not ids or fim != recibo(versao(confirmada[0]), ids):
        raise Recusa("O registro final mudou. Confira as tarefas.")
    validar_filhas(cliente, confirmada, plano, ids)
    return ids


def livre(cliente, corpo, numero, bloqueios=None):
    return impedimento(cliente, corpo, numero, bloqueios) is None


def impedimento(cliente, corpo, numero, bloqueios=None):
    if marca := FATIA.search(corpo or ""):
        return impedimento_da_tarefa(cliente, marca, numero, bloqueios)
    return impedimento_avulsa(cliente, numero, bloqueios)


def ler_confirmada(cliente, spec, selo):
    if versao(spec) != selo:
        return None
    comentarios = cliente.todas(f"issues/{spec['number']}/comments")
    atuais = vigentes(cliente, spec, comentarios)
    try:
        return comentarios, atuais, origem(cliente.repositorio, spec, atuais)
    except Recusa:
        return None


def impedimento_da_tarefa(cliente, marca, numero, bloqueios):
    corpo = marca.string
    selo, indice = marca[2], int(marca[3])
    spec = cliente.pedir("GET", f"issues/{marca[1]}")
    lidos = ler_confirmada(cliente, spec, selo)
    if not lidos:
        motivo = f"a spec #{marca[1]} mudou depois da divisão ou perdeu a confirmação (o plano mudou)"
        return Impedimento(motivo, DIVIDIR_DE_NOVO)
    comentarios, atuais, fonte = lidos
    conferir_registro = (
        f"Confira a spec #{marca[1]}, seus comentários e as sub-issues, e corrija o que o motivo aponta."
    )
    try:
        exigir(spec["body"], comentarios)
        registros = [c for c in comentarios if c["body"].startswith((FIM, PLANO)) and escreve(cliente, c["user"])]
        fim = registro(registros, FIM) or ""
        if not fim and any(r["name"] == ETIQUETA for r in spec["labels"]):
            return Impedimento(f"a divisão da spec #{marca[1]} ainda não terminou")
        plano = conferir(cliente.repositorio, spec, atuais, plano_salvo(registros, selo))
        ids = validar_fim(cliente, (spec, fonte), plano, fim)
        if not 1 <= indice <= len(ids) or ids[indice - 1] != numero:
            return Impedimento(f"vínculo inválido: a spec #{marca[1]} não registra esta tarefa", conferir_registro)
        anteriores = {i: {"number": n} for i, n in enumerate(ids, 1)}
        fatia = plano[indice - 1]
        if tarefa((spec, fonte), indice, fatia, anteriores)["body"] != corpo:
            return Impedimento("o texto da tarefa mudou depois da divisão (o plano mudou)", conferir_registro)
    except Recusa as erro:
        return Impedimento(str(erro), conferir_registro)
    if bloqueios is None:
        bloqueios = cliente.todas(f"issues/{numero}/dependencies/blocked_by")
    if {ids[i - 1] for i in fatia["depende"]} != {b["number"] for b in bloqueios}:
        return Impedimento("vínculo inválido: as dependências não são as do plano", conferir_registro)
    return sem_entrega(cliente, bloqueios)


def sem_entrega(cliente, bloqueios):
    faltam = [
        b
        for b in bloqueios
        if not (prova_da_pr(cliente, b) or entregue_pela_fabrica(cliente, b) or so_falta_a_prova(cliente, b))
    ]
    if fechada := next((b for b in faltam if b.get("state") == "closed"), None):
        saida = "Reabra a dependência e entregue por uma PR que a feche na main."
        return Impedimento(f"a dependência #{fechada['number']} fechou sem entrega comprovada na main", saida)
    return Impedimento("espera a entrega das dependências") if faltam else None


def retomar(cliente, numero, plano, salvo):
    tarefas = existentes(cliente, numero)
    if salvo is not None and len(tarefas) < len(plano):
        segunda = existentes(cliente, numero, "&sort=updated&direction=desc")
        if tarefas != segunda:
            raise Recusa("A criação ficou incerta. Confira as tarefas antes de repetir.")
    filhas = {f["number"] for f in cliente.todas(f"issues/{numero}/sub_issues")}
    if (
        filhas - {t["number"] for t in tarefas.values()}
        or (tarefas and salvo is None)
        or set(tarefas) != set(range(1, len(tarefas) + 1))
        or len(tarefas) > len(plano)
    ):
        raise Recusa("Já existem tarefas fora deste plano. Como conciliá-las?")

    return tarefas, filhas


def dividir(cliente, pedido, proposta, execucao=None):
    with PUBLICACAO:
        publicar(cliente, pedido, proposta, execucao)


def vincular(cliente, gravar, filha, dependencias):
    rota, atual, filhas = filha
    if atual["number"] not in filhas:
        gravar(rota + "/sub_issues", {"sub_issue_id": atual["id"]})
    caminho = f"issues/{atual['number']}/dependencies/blocked_by"
    ligados = {t["id"] for t in cliente.todas(caminho)}
    for id_issue in dependencias:
        if id_issue not in ligados:
            gravar(caminho, {"issue_id": id_issue})


def criar(gravar, dados, comentarios, execucao):
    marca = FATIA.fullmatch(dados["body"].splitlines()[-1])
    prefixo = f"<!-- criacao-da-spec:{marca[2]}:{marca[3]} -->"
    if registro(comentarios, prefixo):
        raise Recusa(f"Criação incerta da tarefa {marca[3]}. Confira a execução antes de repetir.")
    if execucao:
        texto = f"{prefixo}\nReserva da tarefa {marca[3]} na [execução]({execucao})."
        gravar(f"issues/{marca[1]}/comments", {"body": texto})
    return gravar("issues", dados)


def prever_tarefas(confirmada, plano):
    anteriores = {}
    for i, fatia in enumerate(plano, 1):
        tarefa(confirmada, i, fatia, anteriores)
        anteriores[i] = {"number": "9" * 20}


def publicar(cliente, pedido, proposta, execucao):
    numero, selo, autor = pedido
    rota = f"issues/{numero}"
    spec, comentarios, fonte = ler(cliente, numero, selo, autor)
    salvo = plano_salvo(comentarios, selo)
    atuais = vigentes(cliente, spec, comentarios)
    plano = conferir(cliente.repositorio, spec, atuais, proposta if salvo is None else salvo)
    if fim := registro(comentarios, FIM):
        validar_fim(cliente, (spec, fonte), plano, fim)
        return
    tarefas, filhas = retomar(cliente, numero, plano, salvo)

    def gravar(caminho, dados):
        if ler(cliente, numero, selo, autor)[2] != fonte:
            raise Recusa("A confirmação mudou. Pode conferir?")
        exigir_sem_segredo("publicação", dados.get("body", ""))
        return cliente.pedir("POST", caminho, dados)

    if salvo is None:
        prever_tarefas((spec, fonte), plano)
        gravar(rota + "/comments", {"body": lista(plano, selo, fonte)})
    for i, fatia in enumerate(plano, 1):
        dados = tarefa((spec, fonte), i, fatia, tarefas)
        if i not in tarefas:
            tarefas[i] = criar(gravar, dados, comentarios, execucao)
        atual = tarefas[i]
        if any(atual[k] != v for k, v in dados.items()):
            raise Recusa("Uma tarefa já criada mudou. Pode conferir antes de continuar?")
        dependencias = [tarefas[n]["id"] for n in fatia["depende"]]
        vincular(cliente, gravar, (rota, atual, filhas), dependencias)
    ids = [tarefas[i]["number"] for i in range(1, len(plano) + 1)]
    validar_filhas(cliente, (spec, fonte), plano, ids)
    gravar(rota + "/comments", {"body": recibo(selo, ids)})
