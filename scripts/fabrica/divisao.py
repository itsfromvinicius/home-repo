import json
import re
import threading

from scripts.fabrica import porteiro
from scripts.fabrica.agente import PERMISSOES
from scripts.fabrica.entrega import Recusa, exigir_sem_segredo
from scripts.fabrica.escopo_spec import confirmacao, conferir, historias, origem, versao

ETIQUETA = "agent:implement-spec"
PLANO = "<!-- plano-da-spec:"
FIM = "<!-- tarefas-prontas:"
FATIA = re.compile(r"<!-- tarefa-da-spec:(\d+):([a-f0-9]{64}):(\d+) -->")
PUBLICACAO = threading.Lock()


def escreve(cliente, usuario):
    if not usuario or not usuario.get("id"):
        return False
    dado = cliente.pedir("GET", f"collaborators/{usuario['login']}/permission")
    return dado["permission"] in PERMISSOES and dado["user"]["id"] == usuario["id"]


def registro(comentarios, prefixo):
    return next((c["body"] for c in comentarios if c["body"].startswith(prefixo)), None)


def autoria(cliente, spec):
    usuario = spec["user"]
    if usuario.get("login") != "github-actions[bot]":
        return escreve(cliente, usuario)
    corpo = spec.get("body") or ""
    marca = re.search(r"<!-- spec-do-mapa:(\d+) -->\s*\Z", corpo)
    if usuario.get("id") != 41898282 or not marca or corpo.count("<!-- spec-do-mapa:") != 1:
        return False
    link = f"https://github.com/{cliente.repositorio}/issues/{marca[1]}"
    return corpo.startswith("Saiu do mapa [") and corpo.splitlines()[0].endswith(f"]({link}).")


def pedir_confirmacao(spec):
    entregas = historias(spec)
    lista = "\n".join(f"- {h}" for h in entregas[:5])
    return (
        f"Você confirma a spec #{spec['number']} — {spec['title']}? "
        f"São {len(entregas)} histórias. A confirmação vale para o texto completo, incluindo decisões e limites. "
        f"Ela permite dividir em tarefas, sem iniciar a construção.\n\n{lista}\n\n"
        "Se estiver de acordo, use o botão de copiar do bloco abaixo, cole como único texto de um novo "
        f"comentário e reaplique a etiqueta `{ETIQUETA}`.\n\n```text\n{confirmacao(spec)}\n```"
    )


def ler(cliente, numero, selo, autor):
    rota = f"issues/{numero}"
    comentarios = cliente.todas(rota + "/comments")
    spec = cliente.pedir("GET", rota)
    if not escreve(cliente, autor) or not autoria(cliente, spec):
        raise Recusa("Só quem tem escrita pode pedir a divisão de uma spec da casa.")
    if versao(spec) != selo or not any(r["name"] == ETIQUETA for r in spec["labels"]):
        raise Recusa("O pedido mudou. Pode conferir a versão e etiquetar de novo?")
    corpo = spec.get("body") or ""
    mapa = re.search(r"<!-- spec-do-mapa:(\d+) -->\s*\Z", corpo) or re.match(r"# Especificação · (\d+)\n", corpo)
    if "## Decisões de implementação" not in corpo or not mapa:
        raise Recusa("A issue não tem o formato de spec de um mapa.")
    if pai := spec.get("parent_issue_url"):
        caminho = f"issues/{mapa[1]}"
        if pai != f"https://api.github.com/repos/{cliente.repositorio}/{caminho}" or not any(
            r["name"] == "wayfinder:map" for r in cliente.pedir("GET", caminho)["labels"]
        ):
            raise Recusa("A spec só pode ser filha do mapa de origem, não de outra spec.")
    historias(spec)
    exigir_sem_segredo("spec", spec["title"] + "\n" + spec["body"])
    try:
        fonte = origem(cliente.repositorio, spec, comentarios)
    except Recusa as erro:
        raise Recusa(pedir_confirmacao(spec)) from erro
    confiaveis = [c for c in comentarios if escreve(cliente, c.get("user"))]
    return spec, confiaveis, fonte


def plano_salvo(comentarios, selo):
    texto = registro(comentarios, PLANO)
    if texto is None:
        return None
    if not texto.startswith(f"{PLANO}{selo} -->\n"):
        raise Recusa("Já há uma divisão de outra versão. Como conciliar as tarefas existentes?")
    try:
        return json.loads(texto.split("\n")[1])
    except ValueError as erro:
        raise Recusa("O plano salvo foi alterado. Pode conferir?") from erro


def existentes(cliente, numero):
    pagina, achadas = 1, {}
    while True:
        lote = cliente.pedir("GET", f"issues?state=all&per_page=100&page={pagina}")
        for item in lote:
            marca = FATIA.search(item.get("body") or "")
            if not marca or int(marca[1]) != numero or "pull_request" in item or not escreve(cliente, item["user"]):
                continue
            indice = int(marca[3])
            if indice in achadas:
                raise Recusa("Duas tarefas têm a mesma marca. Pode conferir?")
            achadas[indice] = item
        if len(lote) < 100:
            return achadas
        pagina += 1


def tarefa(confirmada, indice, fatia, anteriores):
    spec, fonte = confirmada
    itens = historias(spec)
    entregas = [itens[n - 1] for n in fatia["historias"]]
    numero = spec["number"]
    resumo = entregas[0].split("[")[0].strip()
    titulo = f"#{numero} · {indice}: {resumo[:160]}"
    deps = ", ".join(f"#{anteriores[n]['number']}" for n in fatia["depende"]) or "Nenhuma."
    criterios = "\n".join(f"- [ ] {h}" for h in entregas)
    contexto = spec["body"].split("## Decisões de implementação", 1)[1].split("<!-- spec-do-mapa:")[0].strip()
    corpo = "\n\n".join(
        [
            f"Pai: #{numero}",
            fonte,
            "## Entrega observável",
            *entregas,
            "## Evidências de aceite",
            criterios,
            "## Bloqueado por",
            deps,
            "## Decisões de implementação",
            contexto,
            f"<!-- tarefa-da-spec:{numero}:{versao(spec)}:{indice} -->",
        ]
    )
    exigir_sem_segredo("tarefa", titulo + "\n" + corpo)
    if len(corpo) > 65536:
        raise Recusa("A tarefa não cabe numa issue. Pode reduzir a spec?")
    return {"title": titulo, "body": corpo}


def prs_da_tarefa(cliente, numero):
    for evento in cliente.todas(f"issues/{numero}/timeline"):
        if evento.get("event") != "cross-referenced":
            continue
        item = evento.get("source", {}).get("issue", {})
        rota = f"pulls/{item.get('number')}"
        if (item.get("pull_request") or {}).get("url") != f"https://api.github.com/repos/{cliente.repositorio}/{rota}":
            continue
        pr = cliente.pedir("GET", rota)
        if pr["head"]["ref"].startswith(f"agent/issue-{numero}-") and porteiro.da_fabrica(pr, cliente.repositorio):
            yield pr


def mesclada(cliente, item):
    if item["state"] != "closed" or item.get("state_reason") != "completed":
        return False
    eventos = cliente.todas(f"issues/{item['number']}/events")
    sha = next((e.get("commit_id") for e in reversed(eventos) if e["event"] == "closed"), None)
    prs = cliente.todas(f"commits/{sha}/pulls") if sha else prs_da_tarefa(cliente, item["number"])
    return any(
        pr.get("merged_at")
        and (not sha or pr["merge_commit_sha"] == sha)
        and pr["base"]["ref"] == "main"
        and pr["base"]["repo"]["full_name"] == cliente.repositorio
        for pr in prs
    )


def livre(cliente, corpo, numero, bloqueios=None):
    marca = FATIA.search(corpo or "")
    if not marca:
        return True
    pai, selo, indice = f"issues/{marca[1]}", marca[2], int(marca[3])
    spec = cliente.pedir("GET", pai)
    if versao(spec) != selo:
        return False
    comentarios = cliente.todas(pai + "/comments")
    try:
        fonte = origem(cliente.repositorio, spec, comentarios)
        registros = [c for c in comentarios if c["body"].startswith((FIM, PLANO)) and escreve(cliente, c["user"])]
        fim = registro(registros, f"{FIM}{selo} -->") or ""
        plano = conferir(cliente.repositorio, spec, comentarios, plano_salvo(registros, selo))
        ids = [int(n) for n in re.findall(r"#(\d+)", fim)]
        if len(ids) != len(plano) or not 1 <= indice <= len(ids) or ids[indice - 1] != numero:
            return False
        anteriores = {i: {"number": n} for i, n in enumerate(ids, 1)}
        fatia = plano[indice - 1]
        if tarefa((spec, fonte), indice, fatia, anteriores)["body"] != corpo:
            return False
    except Recusa:
        return False
    if bloqueios is None:
        bloqueios = cliente.todas(f"issues/{numero}/dependencies/blocked_by")
    esperados = {ids[i - 1] for i in fatia["depende"]}
    return esperados <= {b["number"] for b in bloqueios} and all(mesclada(cliente, b) for b in bloqueios)


def retomar(cliente, numero, plano, salvo):
    tarefas = existentes(cliente, numero)
    filhas = {f["number"] for f in cliente.todas(f"issues/{numero}/sub_issues")}
    if (
        filhas - {t["number"] for t in tarefas.values()}
        or (tarefas and salvo is None)
        or set(tarefas) != set(range(1, len(tarefas) + 1))
        or len(tarefas) > len(plano)
    ):
        raise Recusa("Já existem tarefas fora deste plano. Como conciliá-las?")

    return tarefas, filhas


def dividir(cliente, pedido, proposta):
    with PUBLICACAO:
        publicar(cliente, pedido, proposta)


def vincular(cliente, gravar, filha, dependencias):
    rota, atual, filhas = filha
    if atual["number"] not in filhas:
        gravar(rota + "/sub_issues", {"sub_issue_id": atual["id"]})
    caminho = f"issues/{atual['number']}/dependencies/blocked_by"
    ligados = {t["id"] for t in cliente.todas(caminho)}
    for id_issue in dependencias:
        if id_issue not in ligados:
            gravar(caminho, {"issue_id": id_issue})


def publicar(cliente, pedido, proposta):
    numero, selo, autor = pedido
    rota = f"issues/{numero}"
    spec, comentarios, fonte = ler(cliente, numero, selo, autor)
    salvo = plano_salvo(comentarios, selo)
    if registro(comentarios, f"{FIM}{selo} -->"):
        return
    plano = conferir(cliente.repositorio, spec, comentarios, proposta if salvo is None else salvo)
    tarefas, filhas = retomar(cliente, numero, plano, salvo)

    def gravar(caminho, dados):
        if ler(cliente, numero, selo, autor)[2] != fonte:
            raise Recusa("A confirmação mudou. Pode conferir?")
        exigir_sem_segredo("publicação", dados.get("body", ""))
        return cliente.pedir("POST", caminho, dados)

    if salvo is None:
        gravar(rota + "/comments", {"body": f"{PLANO}{selo} -->\n{json.dumps(plano)}\n\n{fonte}"})
    for i, fatia in enumerate(plano, 1):
        dados = tarefa((spec, fonte), i, fatia, tarefas)
        if i not in tarefas:
            tarefas[i] = gravar("issues", dados)
        atual = tarefas[i]
        if any(atual[k] != v for k, v in dados.items()):
            raise Recusa("Uma tarefa já criada mudou. Pode conferir antes de continuar?")
        dependencias = [tarefas[n]["id"] for n in fatia["depende"]]
        vincular(cliente, gravar, (rota, atual, filhas), dependencias)
    ids = [tarefas[i]["number"] for i in range(1, len(plano) + 1)]
    links = ", ".join(f"#{n}" for n in ids)
    gravar(rota + "/comments", {"body": f"{FIM}{selo} -->\nTarefas: {links}. Nenhuma construção iniciada."})
