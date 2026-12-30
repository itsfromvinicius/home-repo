from typing import NamedTuple
from collections.abc import Callable

from scripts.fabrica import entrada, laco, porteiro
from scripts.freios.github_api import ler_pr
from scripts.freios.registro_da_pr import (
    Pr,
    com_veredito,
    decidir,
    do_head_de,
    falta_da_prova,
    grave,
    pr_lida,
    veredito_que_reprova,
    veto,
)
from scripts.freios.registro_texto import igual, linhas_que_valem, valores_de

BLOQUEIO = "agent:blocked"
PESSOA = "needs-a-human"
PARADAS = {BLOQUEIO, PESSOA}
MARCA = "<!-- fabrica:parada-da-pr -->"


class Alvo(NamedTuple):
    cliente: object
    numero: int
    head: str
    exigir: Callable


class Aviso(NamedTuple):
    motivo: str
    quem: str
    acao: str
    etiqueta: str | None = BLOQUEIO


def pergunta(dados):
    campos = [linha.texto for linha in linhas_que_valem(dados["corpo"])]
    if valores_de(campos, "Door") == ["one-way"]:
        return "Decida se a mudança irreversível deve prosseguir."
    pareceres = do_head_de(com_veredito(dados["registros"]), dados["head"])
    pr = Pr(dados["corpo"], dados["head"], registros=dados["registros"])
    if not veto(pr, pareceres):
        return None
    for parecer in pareceres:
        if all(any(igual(v, "sim") for v in valores_de(parecer, k)) for k in ("Muda o produto", "Exige pessoa")):
            return "Responda à decisão de produto indicada na revisão deste commit."
    return None


def checks(cliente, head):
    dados = cliente.pedir("GET", f"commits/{head}/check-runs?per_page=100")
    runs = dados["check_runs"]
    if dados.get("total_count", len(runs)) > len(runs):
        return []
    return runs


def manual(alvo, pr, dados):
    def origem():
        return porteiro.da_implementacao(
            pr, alvo.cliente.repositorio, lambda caminho: alvo.cliente.pedir("GET", caminho)
        )

    return porteiro.dos_arquivos([{"filename": nome} for nome in dados["arquivos"]], origem)


def pendencia(alvo, pr, dados):
    registros, head = dados["registros"], alvo.head
    if veredito_que_reprova(com_veredito(registros), head):
        return Aviso("revisão com achados", "chief", "Encaminhe os achados para conserto e nova revisão.")
    if not entrada.clean(registros, head, dados["autor"]):
        anterior = comentario(alvo)
        if anterior and anterior["body"].endswith(marca_tecnica(alvo)):
            return Aviso("a execução falhou", "chief", "Confira o log e encaminhe o conserto ou a revisão manual.")
        if manual(alvo, pr, dados):
            return Aviso("falta revisão", "chief", "Abra um revisor independente na VPS para este commit.")
        if teto := entrada.teto_da_pr(alvo.cliente, pr, "agent:review", None):
            return Aviso("falta revisão", "chief", teto)
        return Aviso("falta revisão", "Fábrica", "Pedir revisão após retirar a parada.", None)
    if grave(dados["arquivos"]) and falta_da_prova(dados["corpo"], head):
        return Aviso("falta prova", "chief", "Confira a mudança e registre a prova do SHA atual no corpo da PR.")
    sem_parada = dict(dados, etiquetas=dados["etiquetas"] - PARADAS)
    if not decidir(pr_lida(sem_parada, alvo.cliente.repositorio, ".", exigir_historico=True))[0]:
        return Aviso("Registro da PR pendente", "chief", "Confira o parecer e corrija o registro deste commit.")
    return Aviso("resolvido", "Fábrica", "Reavaliar a PR após retirar a parada.", None)


def diagnostico(alvo, pr, dados):
    if pedido := pergunta(dados):
        return Aviso("espera decisão", "dono", pedido, PESSOA)
    if pr.get("mergeable") is False or pr.get("mergeable_state") == "dirty":
        return Aviso("conflito", "chief", "Resolva o conflito com a main e publique a atualização.")
    if dados["etiquetas"] & {"agent:implement", "agent:in-progress"}:
        return Aviso("conserto em curso", "Fábrica", "Concluir a execução e conferir o novo commit.")
    if "agent:review" in dados["etiquetas"]:
        return Aviso("revisão em curso", "Fábrica", "Aguardar o parecer da execução atual.")
    estados = laco.situacoes(checks(alvo.cliente, alvo.head))
    for nome in laco.DO_CODIGO:
        if estados[nome] == laco.VERMELHO:
            return Aviso(f"check vermelho: {nome}", "chief", "Confira o log e encaminhe a correção.")
    if not all(estados[n] == laco.VERDE for n in laco.DO_CODIGO) or pr.get("mergeable") is None:
        return Aviso("verificação pendente", "Fábrica", "Conferir os checks e o estado de mescla após a execução.")
    return pendencia(alvo, pr, dados)


def comentario(alvo):
    for item in alvo.cliente.todas(f"issues/{alvo.numero}/comments"):
        autor = (item.get("user") or {}).get("login")
        if autor == "github-actions[bot]" and (item.get("body") or "").partition("\n")[0] == MARCA:
            return item
    return None


def marca_tecnica(alvo):
    return f"<!-- fabrica:falha {alvo.head} -->"


def comentar(alvo, aviso, tecnica=False, recibo=None):
    texto = (
        f"{MARCA}\n**Estado da PR** · `{alvo.head}`\n\n"
        f"- Motivo: {aviso.motivo}\n- Quem resolve: {aviso.quem}\n- Próxima ação: {aviso.acao}"
    )
    item = comentario(alvo)
    if item and not recibo:
        prefixo = f"<!-- agent:update-branch {alvo.head} "
        recibo = next((l for l in item["body"].splitlines() if l.startswith(prefixo)), None)
    if recibo:
        texto += "\n\n" + recibo
    if tecnica or (item and item["body"].endswith(marca_tecnica(alvo)) and aviso.etiqueta == BLOQUEIO):
        texto += "\n\n" + marca_tecnica(alvo)
    if not item:
        alvo.cliente.pedir("POST", f"issues/{alvo.numero}/comments", {"body": texto})
    elif item["body"] != texto:
        alvo.cliente.pedir("PATCH", f"issues/comments/{item['id']}", {"body": texto})


def parar(alvo, motivo, etiqueta=BLOQUEIO):
    cliente, numero, head, exigir = alvo
    pr = cliente.pedir("GET", f"pulls/{numero}")
    if pr["head"]["sha"] != head or not porteiro.no_laco(pr, cliente.repositorio):
        return
    if etiqueta == PESSOA:
        aviso = Aviso("espera decisão", "dono", motivo, PESSOA)
    else:
        aviso = Aviso(motivo, "chief", "Confira o log e encaminhe o conserto ou a revisão manual.")
    exigir("pr", "edit", str(numero), "--add-label", etiqueta)
    comentar(alvo, aviso, tecnica=etiqueta == BLOQUEIO)


def eventos(alvo):
    ids = {}
    for item in alvo.cliente.todas(f"issues/{alvo.numero}/events"):
        if item["event"] in ("labeled", "unlabeled") and item["label"]["name"] in PARADAS:
            ids[item["label"]["name"]] = item.get("id") if item["event"] == "labeled" else None
    return ids


def retomar(cliente, pr, head, exigir):
    alvo = Alvo(cliente, pr["number"], head, exigir)
    if (
        pr["head"]["sha"] != head
        or pr["draft"]
        or porteiro.da_pr({"pull_request": pr, "repository": pr["base"]["repo"]}, cliente.repositorio)
    ):
        return
    antes = eventos(alvo)
    dados = ler_pr(cliente, alvo.numero)
    etiquetas = dados["etiquetas"] & PARADAS
    if not etiquetas or dados["head"] != head or dados["etiquetas"] != {item["name"] for item in pr["labels"]}:
        return
    aviso = diagnostico(alvo, pr, dados)
    if not all(antes.get(nome) for nome in etiquetas):
        aviso = Aviso(
            "origem da etiqueta pendente", "chief", "Confira o evento de aplicação antes de retirar a etiqueta."
        )
    if cliente.pedir("GET", f"pulls/{alvo.numero}") != pr:
        return
    comentar(alvo, aviso)
    ajustar(alvo, pr, antes, aviso.etiqueta)


def ajustar(alvo, pr, antes, desejada):
    etiquetas = {item["name"] for item in pr["labels"]} & PARADAS
    cliente, _, head, exigir = alvo
    if not all(antes.get(nome) for nome in etiquetas) or eventos(alvo) != antes:
        return
    atual = cliente.pedir("GET", f"pulls/{alvo.numero}")
    campos = ("state", "draft", "base", "head", "user", "labels", "body", "mergeable", "mergeable_state")
    if any(atual.get(k) != pr.get(k) for k in campos) or atual["head"]["sha"] != head:
        return
    args = []
    if desejada and desejada not in etiquetas:
        args.extend(("--add-label", desejada))
    for nome in sorted(etiquetas - {desejada}):
        args.extend(("--remove-label", nome))
    if args:
        exigir("pr", "edit", str(alvo.numero), *args)
