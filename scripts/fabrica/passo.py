import collections
import functools
import os
import subprocess
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from scripts.fabrica import (
    atualiza_aviso,
    entrada,
    estado,
    historico_paradas,
    laco,
    paradas,
    porteiro,
    rigor,
    travas,
    vermelho,
)
from scripts.fabrica.puro import merge_puro
from scripts.freios.github_api import Cliente, corpos_em_ordem, ler_pr
from scripts.freios.registro_da_pr import (
    com_veredito,
    falta_da_prova_grave,
    falta_da_prova_no_head,
    grave,
    veredito_que_reprova,
    veto,
    Pr,
    do_head_de,
)

JA_PRONTA = "Pull request is in clean status"
Bloqueio = collections.namedtuple("Bloqueio", "motivo")
Decisao = collections.namedtuple("Decisao", "pedido dados acao segunda")
REGISTRAR_PROVA = "Registre a prova da ponta atual no corpo da PR."


def gh(*args):
    ambiente = dict(os.environ)
    if token := ambiente.pop("MUTACAO_PAT", None):
        ambiente["GH_TOKEN"] = token
    feito = subprocess.run(["gh", *args], env=ambiente, capture_output=True, text=True, encoding="utf-8", check=False)
    return feito.returncode, (feito.stderr or feito.stdout).strip()


def exigir(*args):
    codigo, dito = gh(*args)
    if codigo:
        raise SystemExit(f"o gh recusou {' '.join(args[:2])}: {dito[:300]}")


def autorizada(cliente, pr):
    repo = cliente.repositorio
    if porteiro.parada(pr):
        return not pr["draft"] and not porteiro.da_pr({"pull_request": pr, "repository": pr["base"]["repo"]}, repo)
    if not porteiro.no_laco(pr, repo) or entrada.permissao_por_id(repo, pr["user"]) not in entrada.PERMISSOES:
        return False
    for evento in reversed(cliente.todas(f"issues/{pr['number']}/events")):
        if evento["event"] == "labeled" and evento["label"]["name"] in porteiro.DE_PR:
            pessoa = evento.get("actor")
            return bool(pessoa) and entrada.permissao_por_id(repo, pessoa) in entrada.PERMISSOES
    return False


def pr_do_ramo(cliente, ramo):
    if not ramo:
        return None
    dono = cliente.repositorio.split("/")[0]
    abertas = cliente.pedir("GET", f"pulls?state=open&head={dono}:{quote(ramo)}&per_page=2")
    if len(abertas) != 1 or abertas[0]["head"]["ref"] != ramo or not autorizada(cliente, abertas[0]):
        return None
    return abertas[0]["number"]


def desarmar(cliente, pr, motivo):
    print(f"#{pr['number']}: {motivo}")
    if cliente.pedir("GET", f"pulls/{pr['number']}")["auto_merge"]:
        exigir("pr", "merge", str(pr["number"]), "--disable-auto")


def sem_prova(proposta, dados, motivo):
    com_fluxo = any(nome.lower().startswith(travas.FLUXOS_DA_PROPOSTA) for nome in dados["arquivos"])
    if com_fluxo or not falta_da_prova_no_head(proposta):
        return paradas.Aviso(motivo, "chief", REGISTRAR_PROVA)
    return "agent:review"


def decidir(pr, dados, acao):
    head = dados["head"]
    registros = dados["registros"]
    todos = com_veredito(registros)
    if acao == "falha":
        return "agent:blocked"
    ruim = veredito_que_reprova(todos, head)
    if not ruim and not entrada.clean(registros, head, dados["autor"]):
        return "agent:review"
    proposta = Pr(dados["corpo"], head, registros=registros, prova=dados.get("prova"))
    if motivo := veto(proposta, do_head_de(todos, head), pessoa=not rigor.conserta(dados, ruim)):
        return paradas.Aviso(motivo, "chief", "Confira o veto e regularize o registro deste commit.")
    if ruim:
        conflitantes = [r for r in registros if getattr(r, "commit_id", head) != head]
        if ruim != "FINDINGS" or veredito_que_reprova(com_veredito(conflitantes), head):
            return "agent:blocked"
        return "agent:implement"
    if grave(dados["arquivos"]) and (motivo := falta_da_prova_grave(proposta)):
        return sem_prova(proposta, dados, motivo)
    return "mesclar"


def automatico(cliente, numero, acao, head):
    pr = cliente.pedir("GET", f"pulls/{numero}")
    repo = cliente.repositorio
    if pr["head"]["sha"] != head or pr["state"] != "open":
        return print(f"#{numero}: evento antigo ou PR fechada")
    if (pr["head"].get("repo") or {}).get("full_name") != repo:
        return print(f"#{numero}: fork")
    if acao == "agenda" and not retomar(cliente, pr):
        return
    if pr["draft"] or pr["base"]["ref"] != "main" or atualiza_aviso.segura_o_laco(pr, acao):
        return desarmar(cliente, pr, f"rascunho, base incorreta ou parada ({acao})")
    if entrada.permissao_por_id(repo, pr["user"]) not in entrada.PERMISSOES:
        desarmar(cliente, pr, "autor sem escrita")
        if acao == "agenda":
            avisar(cliente, pr, "autor sem escrita")
        return
    if porteiro.parada(pr):
        desarmar(cliente, pr, "parada")
        return paradas.explicar(paradas.Alvo(cliente, numero, head, exigir), pr, acao == "falha-parada")
    avaliar(cliente, pr, acao)


def retomar(cliente, pr):
    if porteiro.parada(pr):
        return not pr["draft"]
    if not porteiro.no_laco(pr, cliente.repositorio):
        return False
    if not pr["labels"]:
        return True
    conferir_reserva(cliente, pr, datetime.now(timezone.utc))
    return False


def conferir_reserva(cliente, pr, agora):
    trabalho = {item["name"] for item in pr["labels"]} & laco.OCUPADA
    if not trabalho:
        return
    desarmar(cliente, pr, "trabalho em curso")
    eventos = cliente.todas(f"issues/{pr['number']}/events")
    for evento in reversed(eventos):
        if evento["event"] == "labeled" and evento["label"]["name"] in trabalho:
            inicio = evento.get("created_at")
            if not inicio:
                break
            idade = agora - datetime.fromisoformat(inicio)
            if tentar_repor(cliente, pr, evento, idade) or idade < timedelta(minutes=90):
                return
            break
    atual = cliente.pedir("GET", f"pulls/{pr['number']}")
    if atual["head"]["sha"] != pr["head"]["sha"] or atual["labels"] != pr["labels"]:
        return
    if porteiro.no_laco(atual, cliente.repositorio):
        alvo = paradas.Alvo(cliente, pr["number"], pr["head"]["sha"], exigir)
        motivo = f"reserva longa ou sem início confirmado: {', '.join(sorted(trabalho))}"
        acao = "Confira se a execução ainda roda antes de liberar a reserva ou retomar o trabalho."
        paradas.comentar(alvo, paradas.Aviso(motivo, "chief", acao))


def tentar_repor(cliente, pr, evento, idade):
    if idade < timedelta(minutes=20) or not evento.get("id"):
        return False
    if [e["name"] for e in pr["labels"]] != ["agent:review"]:
        return False
    return repor(cliente, pr, evento["id"])


def marca_reposicao(pr):
    return f"<!-- fabrica:reposicao {pr['head']['sha']} -->"


def reposta(cliente, pr):
    return paradas.do_robo(cliente.todas(f"issues/{pr['number']}/comments"), marca_reposicao(pr))


def ainda_pendente(cliente, pr, identidade, retirada):
    numero = pr["number"]
    dados = ler_pr(cliente, numero)
    if dados["head"] != pr["head"]["sha"] or laco.pergunta(dados):
        return False
    if entrada.clean(dados["registros"], dados["head"], dados["autor"]):
        return False
    if decidir(pr, dados, "agenda") != "agent:review" or espera_merge_puro(pr, dados, "agenda"):
        return False
    if not pode_repor(cliente, pr):
        return False
    return mesma_reserva(cliente, pr, identidade, retirada)


def pode_repor(cliente, pr):
    ler = functools.cache(functools.partial(cliente.pedir, "GET"))

    def cobradas(fluxo):
        runs = entrada.encerradas(cliente, pr, fluxo)
        if runs is None:
            return None
        rodadas = []
        for run in runs:
            if not run["head_sha"] or not run["id"] or not run["conclusion"]:
                return None
            if entrada.contou(run, fluxo, ler, uso="reposicao"):
                rodadas.append(laco.Rodada(run["head_sha"], laco.publicou(run, fluxo, ler)))
            if laco.acabou(rodadas):
                break
        return rodadas

    revisoes = cobradas("agent-review.yml")
    if revisoes is None or laco.no_commit(revisoes, pr):
        return False
    consertos = cobradas("agent-implement-pr.yml")
    return consertos is not None and not laco.acabou(revisoes)


def mesma_reserva(cliente, pr, identidade, retirada):
    numero = pr["number"]
    eventos = [
        e
        for e in cliente.todas(f"issues/{numero}/events")
        if e["event"] in ("labeled", "unlabeled") and e["label"]["name"] == "agent:review"
    ]
    if retirada:
        if not eventos or eventos.pop()["event"] != "unlabeled":
            return False
    if not eventos or eventos[-1]["event"] != "labeled" or eventos[-1]["id"] != identidade:
        return False
    if not autorizada(cliente, pr):
        return False
    runs = entrada.encerradas(cliente, pr, "agent-review.yml")
    if runs is None or any(run["head_sha"] == pr["head"]["sha"] for run in runs):
        return False
    atual = cliente.pedir("GET", f"pulls/{numero}")
    campos = ("state", "base", "head", "user", "draft", "body", "labels", "auto_merge")
    return all(atual[k] == pr[k] for k in campos)


def repor(cliente, pr, identidade):
    if not os.environ.get("MUTACAO_PAT") or pr["auto_merge"] or reposta(cliente, pr):
        return False
    if not ainda_pendente(cliente, pr, identidade, False):
        return False
    teto = porteiro.numero_do_teto(os.environ.get("FABRICA_TETO"))
    fila = os.environ.get("FABRICA_FILA") == porteiro.LIGADA
    if entrada.execucoes_de_hoje(cliente.repositorio, fila, teto) >= teto:
        return False
    numero = pr["number"]
    texto = (
        f"{marca_reposicao(pr)}\nTentativa única de repor a revisão de `{pr['head']['sha']}`. "
        "Se não iniciar, confira com o chief."
    )
    cliente.pedir("POST", f"issues/{numero}/comments", {"body": texto})
    confirmado = reposta(cliente, pr)
    if not confirmado or confirmado["body"] != texto or not ainda_pendente(cliente, pr, identidade, False):
        return False
    editar = estado.editar(exigir, "pr", numero)
    editar(False, "agent:review")
    if ainda_pendente(cliente, dict(pr, labels=[]), identidade, True):
        editar(True, "agent:review")
    return True


def avaliar(cliente, pr, acao):
    numero, head = pr["number"], pr["head"]["sha"]
    if {item["name"] for item in pr["labels"]} & laco.OCUPADA:
        return desarmar(cliente, pr, "trabalho em curso")
    if acao in ("reavaliar-parada", "falha-parada"):
        return
    if acao in ("agenda", "labeled", "retomar") and not autorizada(cliente, pr):
        return avisar(cliente, pr, "falta autorização para retomar o laço")
    dados = ler_pr(cliente, numero)
    if dados["head"] != head:
        return print(f"#{numero}: head mudou")
    aplicar(cliente, pr, dados, acao)


def avisar(cliente, pr, motivo):
    alvo = paradas.Alvo(cliente, pr["number"], pr["head"]["sha"], exigir)
    aviso = paradas.Aviso(motivo, "chief", "Confira o parecer e a autorização desta PR.")
    paradas.comentar(alvo, aviso)


def aplicar(cliente, pr, dados, acao):
    numero, head = pr["number"], dados["head"]
    if dados["etiquetas"] & laco.OCUPADA:
        return desarmar(cliente, pr, "há trabalho ou parada")
    if pergunta := laco.pergunta(dados):
        desarmar(cliente, pr, "espera decisão")
        return paradas.parar(paradas.Alvo(cliente, numero, head, exigir), pergunta, paradas.PESSOA)
    concluir(cliente, pr, dados, acao)


def destino_da_falha(alvo):
    return paradas.parar(alvo, "a execução falhou")


def travar(cliente, pr, dados, pedido):
    segunda = False
    julgado = pedido in ("mesclar", "agent:implement") or isinstance(pedido, paradas.Aviso)
    prova = isinstance(pedido, paradas.Aviso) and pedido.acao == REGISTRAR_PROVA
    pessoa, antes = rigor.trava(dados, pedido, julgado)
    motivo = pessoa or (prova and pedido.motivo)
    if motivo and (antes or travas.exige_caminho_rigoroso(cliente, pr, dados)):
        pedido = Bloqueio(motivo)
    elif pedido == "mesclar":
        pedido = travas.na_mescla(cliente, pr, dados)
        segunda = pedido == "agent:review"
    if pedido == "agent:implement":
        pedido = travas.sem_robo(cliente, pr, dados) or pedido
    return pedido, segunda


def bloquear(cliente, pr, motivo, acao):
    alvo = paradas.Alvo(cliente, pr["number"], pr["head"]["sha"], exigir)
    desarmar(cliente, pr, motivo)
    if acao == "retomar":
        return avisar(cliente, pr, motivo)
    return paradas.parar(alvo, motivo, gravado=True)


def concluir(cliente, pr, dados, acao):
    decidido = vermelho.pedido(cliente, pr, dados, decidir(pr, dados, acao))
    pedido, segunda = travar(cliente, pr, dados, decidido)
    alvo = paradas.Alvo(cliente, pr["number"], dados["head"], exigir)
    if isinstance(pedido, Bloqueio):
        return bloquear(cliente, pr, pedido.motivo, acao)
    if isinstance(pedido, paradas.Aviso):
        desarmar(cliente, pr, pedido.motivo)
        if pedido.gravado:
            estado.na_pr(exigir, pr, pedido.etiqueta, motivo=pedido.motivo)
        return paradas.comentar(alvo, pedido)
    if pedido != "mesclar":
        desarmar(cliente, pr, "falta uma trava neste head")
    if pedido == "agent:review" and not segunda and espera_merge_puro(pr, dados, acao):
        return print(f"#{pr['number']}: aguarda CLEAN do novo head sem gastar revisão")
    encaminhar(cliente, pr, alvo, Decisao(pedido, dados, acao, segunda))


def encaminhar(cliente, pr, alvo, decisao):
    pedido = decisao.pedido
    if decisao.acao == "falha":
        return destino_da_falha(alvo)
    if pedido == "agent:blocked":
        return paradas.parar(alvo, "o veredito deste commit não vale como achado a consertar", gravado=True)
    atual = "" if decisao.segunda else None
    if pedido != "mesclar" and (motivo := entrada.teto_da_pr(cliente, pr, pedido, atual)):
        if motivo == entrada.REPETIDA:
            return avisar(cliente, pr, motivo)
        return paradas.parar(alvo, motivo, gravado=True)
    if pedido == "agent:review" and reposta(cliente, pr):
        return avisar(cliente, pr, "já houve tentativa de repor a revisão neste commit")
    publicar(cliente, pr, pedido, decisao.dados)


def espera_merge_puro(pr, dados, acao):
    if acao == "synchronize":
        return False
    for registro in reversed(dados["registros"]):
        anterior = getattr(registro, "revisao_do_dono", None)
        if anterior and anterior != dados["head"] and entrada.clean(dados["registros"], anterior, dados["autor"]):
            return merge_puro(pr, anterior)
    return False


def confirma_mescla(cliente, pr, dados):
    numero, head = pr["number"], dados["head"]
    if (
        pr["head"]["sha"] != head
        or not porteiro.no_laco(pr, cliente.repositorio)
        or {item["name"] for item in pr["labels"]} != dados["etiquetas"]
        or (pr.get("body") or "") != dados["corpo"]
    ):
        return False
    situacoes = laco.situacoes(laco.checks(cliente, head))
    return all(valor == laco.VERDE for valor in situacoes.values()) and mesmo_parecer(cliente, numero, dados)


def mesmo_parecer(cliente, numero, dados):
    registros = corpos_em_ordem(cliente.todas(f"issues/{numero}/comments") + cliente.todas(f"pulls/{numero}/reviews"))
    return laco.assinatura(registros) == laco.assinatura(dados["registros"])


def desistir(numero, motivo):
    try:
        exigir("pr", "merge", str(numero), "--disable-auto")
    except SystemExit as erro:
        if motivo:
            raise SystemExit(f"{motivo}; {erro}") from erro
        raise


def pedir_mescla(cliente, numero, dados):
    head = dados["head"]
    try:
        exigir("pr", "merge", str(numero), "--auto", "--merge", "--match-head-commit", head)
    except SystemExit as recusa:
        if JA_PRONTA not in str(recusa):
            raise
        atual = cliente.pedir("GET", f"pulls/{numero}")
        if not confirma_mescla(cliente, atual, dados):
            desarmar(cliente, atual, "a PR ou o parecer mudou depois da recusa do auto-merge")
            return False
        exigir("pr", "merge", str(numero), "--merge", "--match-head-commit", head)
    return True


def armar(cliente, pr, dados):
    numero, head = pr["number"], dados["head"]
    if not confirma_mescla(cliente, pr, dados):
        return desarmar(cliente, pr, "a PR ou o parecer mudou ou faltam checks verdes")
    if pr["auto_merge"]:
        return
    if not pedir_mescla(cliente, numero, dados):
        return
    confirmado = False
    motivo = None
    try:
        atual = cliente.pedir("GET", f"pulls/{numero}")
        if atual["state"] == "closed":
            if atual.get("merged") is not True or atual["head"]["sha"] != head:
                motivo = f"#{numero}: fechada sem mescla confirmada de {head}"
                raise SystemExit(motivo)
            confirmado = True
            return
        confirmado = confirma_mescla(cliente, atual, dados)
    finally:
        if not confirmado:
            desistir(numero, motivo)


def publicar(cliente, pr, pedido, dados):
    numero, head = pr["number"], dados["head"]
    atual = cliente.pedir("GET", f"pulls/{numero}")
    if (
        atual["head"]["sha"] != head
        or not porteiro.no_laco(atual, cliente.repositorio)
        or atual["labels"] != pr["labels"]
        or (atual.get("body") or "") != dados["corpo"]
    ):
        if pedido == "mesclar" and atual["head"]["sha"] == head:
            return desarmar(cliente, atual, "a PR mudou durante a decisão")
        return print(f"#{numero}: a PR mudou durante a decisão")
    if pedido == "mesclar":
        armar(cliente, atual, dados)
    elif mesmo_parecer(cliente, numero, dados):
        estado.na_pr(exigir, atual, pedido)


def continuar(cliente, ramo, fluxo, evento=None):
    numero = pr_do_ramo(cliente, ramo)
    if not numero:
        return print("sem PR única e autorizada neste ramo")
    pr = cliente.pedir("GET", f"pulls/{numero}")
    if pr["head"]["ref"] != ramo or not autorizada(cliente, pr):
        return
    head = pr["head"]["sha"]
    if porteiro.parada(pr):
        if evento and evento["HEAD_SHA"] == head:
            falhou = fluxo in ("agent-review.yml", "agent-implement-pr.yml") and evento["CONCLUSAO"] == "failure"
            return automatico(cliente, numero, "falha-parada" if falhou else "reavaliar-parada", head)
        return None
    if fluxo in ("agent-review.yml", "agent-implement-pr.yml") and evento and evento["CONCLUSAO"] == "failure":
        if evento["HEAD_SHA"] != head:
            return print("falha em head anterior")
        fluxo = "falha"
    automatico(cliente, numero, fluxo, head)


def clean_anterior(cliente, env):
    dados = ler_pr(cliente, env["PR"])
    return dados["head"] == env["HEAD_SHA"] and entrada.clean(dados["registros"], env["ANTES"], dados["autor"])


def main(env):
    cliente = Cliente(env)
    acao = env.get("ACAO")
    if not acao:
        return continuar(cliente, env["BRANCH"], env["FLUXO"].split("/")[-1], env)
    historico_paradas.completar(cliente, env)
    if acao == "unlabeled" and env["ETIQUETA"] not in paradas.PARADAS | {atualiza_aviso.ROTULO}:
        acao = "retomar"
    if acao == "synchronize":
        pessoa = {"login": env["ATOR"], "id": int(env["ATOR_ID"])}
        if entrada.permissao_por_id(cliente.repositorio, pessoa) not in entrada.PERMISSOES:
            acao = "sem-escrita"
    if acao == "synchronize":
        pr = cliente.pedir("GET", f"pulls/{env['PR']}")
        if pr["head"]["sha"] == env["HEAD_SHA"] and merge_puro(pr, env["ANTES"]):
            desarmar(cliente, pr, "merge puro da main; falta conferir o parecer anterior")
            if clean_anterior(cliente, env):
                return print(f"#{pr['number']}: aguarda CLEAN do novo head sem gastar revisão")
    automatico(cliente, env["PR"], acao if env["LIGADA"] == "true" else "desligado", env["HEAD_SHA"])


if __name__ == "__main__":
    main(dict(os.environ))
