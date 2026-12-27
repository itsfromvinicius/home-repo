import json
import os
import re

Fail = None
crew = None

PASSO = "esperar-pr"
PRAZO = 300
EVENTOS = ("ci", "revisao", "merge", "head")
SHA = re.compile("[0-9a-f]{40}")


def ligado():
    return os.environ.get("CREW_FIM_PR") == "1" and hasattr(crew.module("crew_recibo"), "entrou_worker")


def arquivo():
    return os.path.join(crew.STATE, "fim-pr.json")


def trancar():
    return crew.module("crew_fila").trancar(arquivo(), PASSO, "esperas de PR ocupadas")


def ler():
    try:
        with open(arquivo(), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return dict(esperas={}, ultimas={})


def gravar(dados):
    crew.write_text(arquivo(), json.dumps(dados, ensure_ascii=False))


def inscrever(dados, meta, alvo, evento):
    nome, inicio = meta["name"], meta["started"]
    chave, head = alvo
    cod = crew.module("crew_recibo").codigo(PASSO, f"{chave}:{head}:{evento}", nome, inicio)
    ficha = dict(nome=nome, inicio=inicio, pr=chave, head=head, evento=evento)
    atual = dados["esperas"].setdefault(cod, ficha)
    if not ficha.items() <= atual.items():
        raise Fail(PASSO, "colisão de recibos")
    return cod


def iniciar_coleta():
    try:
        with trancar():
            dados = ler()
            dados["coleta"] = dados.get("coleta", 0) + 1
            gravar(dados)
            return dados["coleta"]
    except (OSError, ValueError, TypeError, Fail) as erro:
        crew.module("crew_vigia").avisar_erro(PASSO, type(erro).__name__)
        return None


def comando(a):
    nome = os.environ.get("CREW_AGENT_NAME")
    if not ligado() or not nome or crew.module("crew_empurrar").destino():
        raise Fail(PASSO, "exige worker local e vigia com recibos de PR")
    meta = crew.read_meta(nome)
    alvo = re.fullmatch(r"([\w.-]+)#([1-9]\d*)", a.alvo)
    if not alvo or alvo[1] not in crew.load("repos.json") or not SHA.fullmatch(a.head) or a.evento not in EVENTOS:
        raise Fail(PASSO, "use repo#N e SHA inteiro")
    if meta.get("closed") or crew.module("crew_uma_revisao").e_revisao(meta.get("type")) or meta.get("name") != nome:
        raise Fail(PASSO, "exige worker ativo fora da revisão")
    with trancar():
        dados = ler()
        ultima = dados["ultimas"].get(a.alvo, {})
        if a.head in ultima.get("antigos", []):
            raise Fail(PASSO, "head já substituído")
        cod = inscrever(dados, meta, (a.alvo, a.head), a.evento)
        ficha = dados["esperas"][cod]
        ficha.pop("implicita", None)
        ficha.setdefault("apos", dados.get("coleta", 0))
        if ultima.get("head") and ultima["head"] != a.head:
            ficha["anterior"] = ultima["head"]
        gravar(dados)
    return dict(ok=True, id=cod, recibo=dados["esperas"][cod].get("recibo"))


def registrar(sub):
    p = sub.add_parser(PASSO, help="avise este worker no fim do CI, revisão registrada, merge ou troca de head")
    p.add_argument("alvo", metavar="repo#N")
    p.add_argument("head")
    p.add_argument("evento", choices=EVENTOS)
    p.set_defaults(fn=comando)


def conferir(item, meta, cod):
    if not meta or meta.get("started") != item["inicio"]:
        return False
    recibo = crew.module("crew_recibo")
    if recibo.entrou_worker(meta, cod):
        item["recibo"] = crew.now()
        return True
    if meta.get("closed") or crew.module("crew_uma_revisao").e_revisao(meta.get("type")):
        return False
    if not meta.get("pane") or crew.worker_state(meta) == "gone":
        return False
    if not item.get("enviado"):
        atual = crew.read_meta(item["nome"])
        if atual.get("closed") or atual.get("started") != item["inicio"] or atual.get("pane") != meta["pane"]:
            return False
        texto = f"[time] {item['pr']} {item['head']}: {item['resultado']}. {recibo.marca(cod)}"
        crew.send(PASSO, meta["pane"], texto)
        item["enviado"] = crew.now()
    return crew.time.time() - item["desde"] < PRAZO


def entregar(dados, cod, item, meta):
    antes = item.copy()
    try:
        aguardar = conferir(item, meta, cod)
    except (OSError, ValueError, Fail):
        aguardar = False
    if antes != item:
        gravar(dados)
    if not aguardar and not item.get("escalado"):
        try:
            crew.module("crew_chefes").escrever(
                "chief", f"[time] Sem recibo de entrega: fim-pr.json, referência {cod}. Confira o destino."
            )
        except (OSError, Fail):
            return
        item["escalado"] = crew.now()
        gravar(dados)


def concluir(item, texto):
    item.update(resultado=texto, desde=crew.time.time())


def invalidar(esperas, novo):
    primeiros = {}
    for cod, item in esperas.items():
        if item["head"] == novo:
            item.pop("anterior", None)
        if item.get("recibo") or novo in (item["head"], item.get("anterior")):
            continue
        if item.get("enviado") or item.get("anulada"):
            continue
        chave = item["nome"], item["inicio"], item["head"]
        if chave in primeiros:
            item["anulada"] = primeiros[chave]
        else:
            primeiros[chave] = cod
            item.setdefault("desde", crew.time.time())
            item["resultado"] = "head mudou para " + novo + "; espera antiga cancelada"


def autor_unico(metas, repo, pr):
    if pr.get("fork") is not False:
        return None
    candidatos = [
        m
        for m in metas
        if not m.get("closed")
        and m.get("started")
        and m.get("repo") == repo
        and m.get("branch") == pr["branch"]
        and m.get("type") in ("implement", "fix")
    ]
    return candidatos[0] if len(candidatos) == 1 else None


def inscrever_autor(dados, meta, atual, anterior):
    if not meta or not anterior:
        return
    chave, head = atual["pr"], atual["head"]
    if anterior["head"] != head:
        cod = inscrever(dados, meta, (chave, anterior["head"]), "head")
        dados["esperas"][cod]["implicita"] = True
        return
    for evento, resultado in atual["resultados"].items():
        if resultado and anterior["resultados"].get(evento) != resultado:
            cod = inscrever(dados, meta, (chave, head), evento)
            dados["esperas"][cod]["implicita"] = True


def observar(dados, metas, repo, pr):
    head = pr["head"]
    chave = pr["chave"]
    esperas = {k: v for k, v in dados["esperas"].items() if v["pr"] == chave}
    anterior = dados["ultimas"].get(chave, {})
    antigos = anterior.get("antigos", [])
    quando = pr.get("atualizada", "")
    if not SHA.fullmatch(head or "") or head in antigos or quando < anterior.get("quando", ""):
        return
    if anterior and anterior["head"] != head:
        antigos.append(anterior["head"])
    atual = dict(pr=chave, head=head, antigos=antigos, resultados=pr["resultados"], quando=quando)
    dados["ultimas"][chave] = atual
    if not any(
        not i.get("implicita")
        and not i.get("anulada")
        and (i["head"] in (head, anterior.get("head")) or not i.get("resultado"))
        for i in esperas.values()
    ):
        inscrever_autor(dados, autor_unico(metas.values(), repo, pr), atual, anterior)
        esperas = {k: v for k, v in dados["esperas"].items() if v["pr"] == chave}
    aplicar(esperas, pr)


def aplicar(esperas, pr):
    head = pr["head"]
    anteriores = {}
    for cod, item in esperas.items():
        if item.get("apos", 0) < pr["coleta"]:
            anteriores[cod] = item
        elif item["head"] != head:
            item["anterior"] = head
    invalidar(anteriores, head)
    for item in anteriores.values():
        resultado = pr["resultados"].get(item["evento"])
        if item["head"] == head and resultado and "resultado" not in item and not item.get("anulada"):
            concluir(item, resultado)


def processar(prs, lidos, coleta):
    with trancar():
        dados = ler()
        if lidos and coleta != dados.get("coleta"):
            return
        if not lidos and not dados.get("pendentes", True):
            return
        metas = {m["name"]: m for m in crew.workers(True)}
        for repo in lidos:
            for pr in prs[repo]:
                observar(dados, metas, repo, pr)
        pendentes = {
            cod: i
            for cod, i in dados["esperas"].items()
            if i.get("resultado") and not i.get("recibo") and not i.get("anulada")
        }
        dados["pendentes"] = bool(pendentes)
        gravar(dados)
        for cod, item in pendentes.items():
            entregar(dados, cod, item, metas.get(item["nome"]))


def rodada(prs, lidos, coleta=None):
    try:
        processar(prs, lidos, coleta)
        return True
    except (OSError, ValueError, TypeError, KeyError, Fail) as erro:
        crew.module("crew_vigia").avisar_erro(PASSO, type(erro).__name__)
        return False
