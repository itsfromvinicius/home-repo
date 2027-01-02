import re
from typing import NamedTuple
from collections.abc import Callable

from scripts.fabrica import entrada, espera_fluxo, espera_sim, estado, laco, porteiro, rodadas
from scripts.freios.registro_da_pr import (
    Pr,
    com_veredito,
    de_seguranca,
    decidir,
    falta_da_prova_no_head,
    grave,
    ler_registro,
    pr_lida,
    veredito_que_reprova,
)
from scripts.freios.sim_no_pedido import ler_julgada

BLOQUEIO = "agent:blocked"
PESSOA = "needs-a-human"
PARADAS = {BLOQUEIO, PESSOA}
CHECK_VERMELHO = "- Check vermelho agora: "
MARCA = "<!-- fabrica:parada-da-pr -->"
LIBERA = {
    "chief": "CLEAN de revisor independente neste commit, prova quando exigida e checks verdes; só então o chief "
    "retira a etiqueta. O CLEAN vale mesmo com conserto do próprio revisor. Commit novo exige conferir tudo de novo.",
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
    libera: str = ""
    gravado: bool = False
    espera: str = ""
    decisao: str = ""


PARA_O_DONO = re.compile(r"^## Para o dono decidir\n\n\*\*[^*\n]+:\*\* (.+)$", re.M)


def pergunta_do_revisor(dados):
    do_head = [r for r in dados["registros"] if f"Head: {dados['head']}" in r.splitlines()]
    return next((achada[1] for r in reversed(do_head) if (achada := PARA_O_DONO.search(r.replace("\r", "")))), None)


def decisao_do_dono(dados, pergunta):
    do_revisor, motivo = pergunta_do_revisor(dados), dados.get("sim_do_pedido")
    if do_revisor and motivo:
        return f"{do_revisor} Por que chama: {motivo}."
    return do_revisor or pergunta


def linha_da_decisao(aviso):
    decisao = aviso.decisao or (aviso.acao if aviso.quem == "dono" else "")
    if aviso.etiqueta != PESSOA or not decisao:
        return ""
    return f"\n- Decisão nova: {' '.join(decisao.split())}"


CONFIRA = "Veja a causa no comentário da execução; se não houver, confira o log e encaminhe o conserto."
FALHA = Aviso("a execução falhou", "chief", CONFIRA)
FALHA_RESERVADA = Aviso(
    "o conserto parou e o parecer traz achado de segurança, cujo detalhe não é publicado",
    "chief",
    "Ache o ponto lendo o diff e conserte à mão no ramo, sem publicar o detalhe.",
)
ACOES = {
    "teto de rodadas": "Leia o último parecer e conserte à mão no ramo; o robô não abre outra rodada.",
    "a prova deste commit não saiu": "Leia a saída da última tentativa, na revisão deste commit, e prove à mão no ramo; "
    "o robô não tenta de novo.",
    "o registro de revisão diz Exige pessoa": "Leve a pergunta do parecer ao dono e registre a resposta neste commit.",
    "o veredito deste commit": "Peça ao revisor um registro com Veredito CLEAN ou FINDINGS neste commit.",
}


def pendencia(alvo, pr, dados):
    registros, head = dados["registros"], alvo.head
    if veredito_que_reprova(com_veredito(registros), head):
        return Aviso("revisão com achados", "chief", "Encaminhe os achados para conserto e nova revisão.")
    if not entrada.clean(registros, head, dados["autor"]):
        anterior = comentario(alvo)
        if anterior and anterior["body"].endswith(marca_tecnica(alvo)):
            return FALHA
        if teto := entrada.teto_da_pr(alvo.cliente, pr, "agent:review", None):
            return Aviso("falta revisão", "chief", teto)
        return Aviso(
            "falta revisão",
            "chief",
            "Confirme a liberação antes de pedir revisão; quem revisar repete os testes dos achados.",
        )
    proposta = Pr(dados["corpo"], head, prova=dados.get("prova"), herdado=dados.get("herdado"))
    if grave(dados["arquivos"]) and falta_da_prova_no_head(proposta):
        return Aviso(
            "falta prova",
            "chief",
            "Peça agent:implement: ele escreve o teste e um script confere que falha sem a mudança e passa com ela. "
            "O registro manual também vale.",
        )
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
    if pedido := laco.pergunta(dados):
        return Aviso("espera decisão", "dono", pedido, PESSOA, decisao=decisao_do_dono(dados, pedido))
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
    completo = lote["total_count"] == len(runs)
    runs = [*runs, *rodadas.despachadas(alvo.cliente, fluxo, pr, runs)]
    if any(r["head_sha"] == alvo.head and r["status"] != "completed" for r in runs):
        if BLOQUEIO not in dados["etiquetas"]:
            return ativo
    elif (anterior := comentario(alvo)) and anterior["body"].endswith(marca_tecnica(alvo)):
        return FALHA
    elif fluxo == "agent-review.yml" and completo:
        if not entrada.clean(dados["registros"], alvo.head, dados["autor"]):
            teto = entrada.teto_da_pr(alvo.cliente, pr, "agent:review", None)
            motivo = teto or "pedido de revisão preso sem execução"
            return Aviso(motivo, "chief", "Confira o bloqueio antes de retomar a revisão.")
    return Aviso("bloqueio com reserva", "chief", "Confira a execução e o motivo da recusa antes de retomar.")


def diagnostico_dos_checks(alvo, pr, dados):
    estados = laco.situacoes(laco.checks(alvo.cliente, alvo.head))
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
    texto += linha_da_decisao(aviso)
    if libera := aviso.libera or LIBERA.get(aviso.quem):
        texto += f"\n- O que libera: {libera}"
    if aviso.tambem:
        texto += f"\n- Também: {aviso.tambem}"
    item = comentario(alvo)
    if item and not recibo:
        prefixo = f"<!-- agent:update-branch {alvo.head} "
        recibo = next((l for l in item["body"].splitlines() if l.startswith(prefixo)), None)
    tecnica = tecnica or (item and item["body"].endswith(marca_tecnica(alvo)) and aviso.etiqueta == BLOQUEIO)
    espera = aviso.espera and espera_sim.marca(alvo.head, aviso.espera)
    marcas = (recibo, aviso.gravado and marca_do_motivo(alvo), espera, tecnica and marca_tecnica(alvo))
    texto += "".join(f"\n\n{marca}" for marca in marcas if marca)
    if not item:
        alvo.cliente.pedir("POST", f"issues/{alvo.numero}/comments", {"body": texto})
    elif item["body"] != texto:
        alvo.cliente.pedir("PATCH", f"issues/comments/{item['id']}", {"body": texto})


def marca_do_motivo(alvo):
    return f"<!-- fabrica:motivo {alvo.head} -->"


def motivo_gravado(alvo, pr):
    nomes, anterior = {item["name"] for item in pr["labels"]}, comentario(alvo)
    if not anterior or nomes.isdisjoint(PARADAS):
        return False
    if BLOQUEIO not in nomes:
        return bool(espera_sim.MARCA.search(anterior["body"]))
    return marca_do_motivo(alvo) in anterior["body"]


def falha_da_execucao(dados):
    lidos = (r for r in dados["registros"] if veredito_que_reprova(com_veredito([r]), dados["head"]))
    return FALHA_RESERVADA if any(de_seguranca(um) for r in lidos for um in ler_registro(r)[1]) else FALHA


def anotar_checks(alvo):
    anterior = comentario(alvo)
    estados = laco.situacoes(laco.checks(alvo.cliente, alvo.head))
    cabecalho, itens, *marcas = anterior["body"].split("\n\n")
    linhas = [linha for linha in itens.split("\n") if not linha.startswith(CHECK_VERMELHO)]
    linhas += [CHECK_VERMELHO + nome for nome in laco.DO_CODIGO if estados[nome] == laco.VERMELHO]
    texto = "\n\n".join([cabecalho, "\n".join(linhas), *marcas])
    if texto != anterior["body"]:
        alvo.cliente.pedir("PATCH", f"issues/comments/{anterior['id']}", {"body": texto})


def acao_de(motivo):
    return next((acao for inicio, acao in ACOES.items() if motivo.startswith(inicio)), CONFIRA)


def parar(alvo, motivo, etiqueta=BLOQUEIO, gravado=False):
    cliente, numero, head, exigir = alvo
    pr = cliente.pedir("GET", f"pulls/{numero}")
    if pr["head"]["sha"] != head or not porteiro.no_laco(pr, cliente.repositorio):
        return
    if {item["name"] for item in pr["labels"]} & laco.OCUPADA:
        return
    if etiqueta == PESSOA:
        aviso = Aviso("espera decisão", "dono", motivo, PESSOA, espera=espera_sim.SO_O_SIM)
    else:
        aviso = Aviso(motivo, "chief", acao_de(motivo))
    estado.na_pr(exigir, pr, etiqueta, motivo=aviso.motivo)
    comentar(alvo, aviso._replace(gravado=gravado), tecnica=etiqueta == BLOQUEIO)


def explicar(alvo, pr, falha):
    cliente, numero, head, _ = alvo
    if porteiro.da_pr({"pull_request": pr, "repository": pr["base"]["repo"]}, cliente.repositorio):
        return
    if espera_fluxo.explica_a_parada(cliente, pr):
        return
    if not falha and motivo_gravado(alvo, pr):
        return anotar_checks(alvo)
    dados = ler_julgada(cliente, numero)
    if dados["head"] != head or dados["etiquetas"] != {item["name"] for item in pr["labels"]}:
        return
    aviso = falha_da_execucao(dados) if falha else diagnostico(alvo, pr, dados)
    atual = cliente.pedir("GET", f"pulls/{numero}")
    campos = ("state", "draft", "base", "head", "user", "labels", "body", "mergeable", "mergeable_state")
    if atual["head"]["sha"] == head and all(atual.get(k) == pr.get(k) for k in campos):
        comentar(alvo, aviso, tecnica=falha)
