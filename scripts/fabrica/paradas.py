from typing import NamedTuple
from collections.abc import Callable

from scripts.fabrica import entrada, estado, laco, porteiro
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
from scripts.freios.registro_texto import igual, linhas_que_valem, valores_de, valores_distintos

BLOQUEIO = "agent:blocked"
PESSOA = "needs-a-human"
PARADAS = {BLOQUEIO, PESSOA}
MARCA = "<!-- fabrica:parada-da-pr -->"
LIBERA = {
    "chief": "CLEAN de revisor independente neste commit, prova quando exigida e checks verdes; só então o chief "
    "retira a etiqueta. Correção do revisor em arquivo grave não vale como CLEAN. Commit novo exige conferir tudo de novo.",
    "dono": "a resposta do dono, registrada na revisão oficial deste commit.",
}


class Alvo(NamedTuple):
    cliente: object
    numero: int
    head: str
    exigir: Callable


class Aviso(NamedTuple):
    motivo: str
    quem: str
    acao: str
    etiqueta: str = BLOQUEIO
    tambem: str = ""


FALHA = Aviso("a execução falhou", "chief", "Confira o log e encaminhe o conserto ou a revisão manual.")


def pergunta(dados):
    campos = [linha.texto for linha in linhas_que_valem(dados["corpo"])]
    sem_volta = valores_distintos(campos, "Door") == ["one-way"]
    registros, head = dados["registros"], dados["head"]
    if sem_volta:
        registros = [r for r in registros if do_head_de(com_veredito([r]), head)][-1:]
    pareceres = do_head_de(com_veredito(registros), head)
    if not veto(Pr(dados["corpo"], head, registros=registros), pareceres):
        return None
    if sem_volta:
        return "Decida se a mudança irreversível deve prosseguir."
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

    arquivos = [{"filename": nome} for nome in dados["arquivos"]]
    ramo_do_repo = porteiro.do_repositorio(pr, alvo.cliente.repositorio)
    return porteiro.dos_arquivos(arquivos, origem, ramo_do_repo=ramo_do_repo)


def revisao_manual(alvo, pr, dados):
    registros = dados["registros"]
    if veredito_que_reprova(com_veredito(registros), alvo.head) or entrada.clean(registros, alvo.head, dados["autor"]):
        return None
    if motivo := manual(alvo, pr, dados):
        return Aviso(
            f"falta revisão: {motivo.partition(': ')[0]}",
            "chief",
            "Abra um revisor independente na VPS para este commit e repita nele os testes dos achados.",
        )
    return None


def pendencia(alvo, pr, dados):
    registros, head = dados["registros"], alvo.head
    if veredito_que_reprova(com_veredito(registros), head):
        return Aviso("revisão com achados", "chief", "Encaminhe os achados para conserto e nova revisão.")
    if not entrada.clean(registros, head, dados["autor"]):
        anterior = comentario(alvo)
        if anterior and anterior["body"].endswith(marca_tecnica(alvo)):
            return FALHA
        if aviso := revisao_manual(alvo, pr, dados):
            return aviso
        if teto := entrada.teto_da_pr(alvo.cliente, pr, "agent:review", None):
            return Aviso("falta revisão", "chief", teto)
        return Aviso("falta revisão", "chief", "Confirme a liberação antes de pedir revisão.")
    if grave(dados["arquivos"]) and falta_da_prova(dados["corpo"], head):
        return Aviso("falta prova", "chief", "Confira a mudança e registre a prova do SHA atual no corpo da PR.")
    sem_parada = dict(dados, etiquetas=dados["etiquetas"] - PARADAS)
    if not decidir(pr_lida(sem_parada, alvo.cliente.repositorio, ".", exigir_historico=True))[0]:
        return Aviso("Registro da PR pendente", "chief", "Confira o parecer e corrija o registro deste commit.")
    return liberacao(dados["etiquetas"])


def liberacao(etiquetas):
    if PESSOA in etiquetas:
        return Aviso(
            "liberação pendente",
            "chief",
            "Confira se precisa mesmo do dono; se não, resolva e retire a etiqueta",
            PESSOA,
        )
    return Aviso("liberação pendente", "chief", "Confira com quem interrompeu a PR se pode retirar a etiqueta.")


def verificacao_pendente(alvo, pr, dados):
    verificacao = Aviso("verificação pendente", "Fábrica", "Conferir os checks e o estado de mescla após a execução.")
    if BLOQUEIO in dados["etiquetas"] and (aviso := revisao_manual(alvo, pr, dados)):
        return aviso._replace(tambem=f"{verificacao.motivo} ({verificacao.quem}): {verificacao.acao}")
    if BLOQUEIO in dados["etiquetas"]:
        return liberacao(dados["etiquetas"])._replace(tambem=verificacao.motivo)
    return verificacao


def teto_da_parada(alvo, pr, dados):
    if BLOQUEIO not in dados["etiquetas"] or entrada.clean(dados["registros"], alvo.head, dados["autor"]):
        return None
    reprovada = veredito_que_reprova(com_veredito(dados["registros"]), alvo.head)
    pedido = "agent:implement" if reprovada else "agent:review"
    if teto := entrada.teto_da_pr(alvo.cliente, pr, pedido, ""):
        return Aviso(teto, "chief", "Confira o log e encaminhe o conserto ou a revisão manual.")
    return None


def diagnostico(alvo, pr, dados):
    if pedido := pergunta(dados):
        return Aviso("espera decisão", "dono", pedido, PESSOA)
    if pr.get("mergeable") is False or pr.get("mergeable_state") == "dirty":
        return Aviso("conflito", "chief", "Resolva o conflito com a main e publique a atualização.")
    reservas = dados["etiquetas"] & {"agent:review", "agent:implement", "agent:in-progress"}
    if reservas:
        return trabalho_reservado(alvo, pr, dados, reservas)
    return diagnostico_dos_checks(alvo, pr, dados)


def trabalho_reservado(alvo, pr, dados, reservas):
    if reservas == {"agent:review"}:
        fluxo = "agent-review.yml"
        ativo = Aviso("revisão em curso", "Fábrica", "Aguardar o parecer da execução atual.")
    else:
        fluxo = "agent-implement-pr.yml"
        ativo = Aviso("conserto em curso", "Fábrica", "Concluir a execução e conferir o novo commit.")
    caminho = entrada.historico(fluxo, pr["head"]["ref"])
    lote = alvo.cliente.pedir("GET", f"{caminho}&page=1")
    runs = lote["workflow_runs"]
    if any(r["head_sha"] == alvo.head and r["status"] != "completed" for r in runs):
        if BLOQUEIO not in dados["etiquetas"]:
            return ativo
    elif (anterior := comentario(alvo)) and anterior["body"].endswith(marca_tecnica(alvo)):
        return FALHA
    elif fluxo == "agent-review.yml" and lote["total_count"] == len(runs):
        if not entrada.clean(dados["registros"], alvo.head, dados["autor"]):
            teto = entrada.teto_da_pr(alvo.cliente, pr, "agent:review", None)
            motivo = teto or "pedido de revisão preso sem execução"
            return Aviso(motivo, "chief", "Confira o bloqueio antes de retomar a revisão.")
    return Aviso("bloqueio com reserva", "chief", "Confira a execução e o motivo da recusa antes de retomar.")


def diagnostico_dos_checks(alvo, pr, dados):
    estados = laco.situacoes(checks(alvo.cliente, alvo.head))
    for nome in laco.DO_CODIGO:
        if estados[nome] == laco.VERMELHO:
            return Aviso(f"check vermelho: {nome}", "chief", "Confira o log e encaminhe a correção.")
    if aviso := teto_da_parada(alvo, pr, dados):
        return aviso
    if all(estados[n] == laco.VERDE for n in laco.DO_CODIGO) and pr.get("mergeable") is not None:
        return pendencia(alvo, pr, dados)
    return verificacao_pendente(alvo, pr, dados)


def do_robo(comentarios, marca):
    for item in comentarios:
        autor = (item.get("user") or {}).get("login")
        if autor == "github-actions[bot]" and (item.get("body") or "").partition("\n")[0] == marca:
            return item
    return None


def comentario(alvo):
    return do_robo(alvo.cliente.todas(f"issues/{alvo.numero}/comments"), MARCA)


def marca_tecnica(alvo):
    return f"<!-- fabrica:falha {alvo.head} -->"


def comentar(alvo, aviso, tecnica=False, recibo=None):
    texto = (
        f"{MARCA}\n**Estado da PR** · `{alvo.head}`\n\n"
        f"- Motivo: {aviso.motivo}\n- Quem resolve: {aviso.quem}\n- Próxima ação: {aviso.acao}"
    )
    if libera := LIBERA.get(aviso.quem):
        texto += f"\n- O que libera: {libera}"
    if aviso.tambem:
        texto += f"\n- Também: {aviso.tambem}"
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
    if {item["name"] for item in pr["labels"]} & laco.OCUPADA:
        return
    if etiqueta == PESSOA:
        aviso = Aviso("espera decisão", "dono", motivo, PESSOA)
    else:
        aviso = Aviso(motivo, "chief", "Confira o log e encaminhe o conserto ou a revisão manual.")
    estado.na_pr(exigir, pr, etiqueta)
    comentar(alvo, aviso, tecnica=etiqueta == BLOQUEIO)


def explicar(alvo, pr, falha):
    cliente, numero, head, _ = alvo
    if porteiro.da_pr({"pull_request": pr, "repository": pr["base"]["repo"]}, cliente.repositorio):
        return
    dados = ler_pr(cliente, numero)
    if dados["head"] != head or dados["etiquetas"] != {item["name"] for item in pr["labels"]}:
        return
    aviso = FALHA if falha else diagnostico(alvo, pr, dados)
    atual = cliente.pedir("GET", f"pulls/{numero}")
    campos = ("state", "draft", "base", "head", "user", "labels", "body", "mergeable", "mergeable_state")
    if atual["head"]["sha"] == head and all(atual.get(k) == pr.get(k) for k in campos):
        comentar(alvo, aviso, tecnica=falha)
