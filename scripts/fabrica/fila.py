import datetime
import functools
import os
import sys
from typing import NamedTuple
from urllib.error import HTTPError
from urllib.parse import quote, unquote

from scripts.fabrica import achado, diagnostico, divisao, entrada, estado, liberacao, porteiro, recibo
from scripts.fabrica import dependencia_de_pr
from scripts.fabrica import repo_de_trabalho as rt
from scripts.freios.github_api import Cliente, ErroDoGitHub

IMPLEMENTAR = "agent:implement"
ESPERA = "agent:queued"
ATIVA = "agent:in-progress"
PARADAS = {"agent:blocked", "needs-a-human"}
TRABALHO_DE_PR = {IMPLEMENTAR, ATIVA, "agent:review"}
MAX_IMPLEMENTACOES = 5
MAX_PRS_PENDENTES = 10


class Pedido(NamedTuple):
    numero: int
    chegada: str
    etiquetas: frozenset
    corpo: str = ""
    ultima: str = ""
    anterior: str = ""


class Fila(NamedTuple):
    pedidos: list[Pedido]
    elegiveis: set[int]


def etiquetas(item):
    return frozenset(marca["name"] for marca in item["labels"])


def sobras(ativas, pendentes):
    return {
        f"limite de {MAX_IMPLEMENTACOES} implementações": MAX_IMPLEMENTACOES - ativas,
        f"limite de {MAX_PRS_PENDENTES} PRs": MAX_PRS_PENDENTES - pendentes - ativas,
    }


def chegada(eventos, pode_pedir):
    return historico(eventos, pode_pedir)[0]


def historico(eventos, pode_pedir):
    marcas = {}
    desde = None
    anterior = ultima = ""
    for evento in eventos:
        acao, marca = evento["event"], (evento.get("label") or {}).get("name")
        if marca not in (IMPLEMENTAR, ESPERA):
            continue
        if acao == "labeled":
            if not marcas:
                desde = evento["created_at"]
                anterior = ultima = ""
            if marca == IMPLEMENTAR:
                anterior, ultima = ultima, evento["created_at"]
            marcas[marca] = evento["actor"]
        elif acao == "unlabeled":
            marcas.pop(marca, None)
    autorizado = marcas and all(pode_pedir(pessoa) for pessoa in marcas.values())
    return desde if autorizado else None, ultima, anterior


def pendentes(prs):
    marcas = map(etiquetas, prs)
    return sum(bool(m & TRABALHO_DE_PR) and estado.ESPERA_CONSERTO not in m for m in marcas)


def a_espera_de_execucao(prs, conserto_ligado):
    pedidas = {IMPLEMENTAR, "agent:review"} if conserto_ligado else {"agent:review"}
    return sum(bool(marcas & pedidas) and not marcas & (PARADAS | {ATIVA}) for marcas in map(etiquetas, prs))


def sobra_do_dia(cliente, ambiente, prs, lugares):
    reservadas = a_espera_de_execucao(prs, ambiente.get("FABRICA_REVISAO") == porteiro.LIGADA)
    teto = porteiro.numero_do_teto(ambiente.get("FABRICA_TETO"))
    usadas = entrada.execucoes_de_hoje(cliente.repositorio, True, teto, lugares + reservadas)
    return teto - usadas - reservadas


def capacidade(restam, do_dia):
    lugares = max(0, min(restam.values()))
    if lugares:
        restam = restam | {"teto do dia": do_dia(lugares)}
        lugares = max(0, min(restam.values()))
    return lugares, " e ".join(nome for nome, resta in restam.items() if resta <= 0)


def pode_pedir(cliente):
    permissoes = {}

    def consultar(pessoa):
        if not pessoa:
            return False
        chave = pessoa["id"]
        if chave not in permissoes:
            permissoes[chave] = entrada.permissao_por_id(cliente.repositorio, pessoa) in entrada.PERMISSOES
        return permissoes[chave]

    return consultar


def issues_com(cliente, marca, *, incluir_fechadas=False):
    filtro = "all" if incluir_fechadas else "open"
    caminho = f"repos/{cliente.repositorio}/issues?state={filtro}&labels={marca}&per_page=100"
    return {i["number"]: i for i in entrada.paginas(caminho) if "pull_request" not in i}


def prs_abertas(cliente, base):
    caminho = f"repos/{cliente.repositorio}/pulls?state=open&base={quote(base, safe='')}&per_page=100"
    return [pr for pr in entrada.paginas(caminho) if da_fabrica(pr, cliente.repositorio)]


def da_fabrica(pr, repo):
    if porteiro.da_pr({"pull_request": pr, "repository": pr["base"]["repo"]}, repo):
        return False
    return porteiro.da_fabrica(pr, repo) or bool(etiquetas(pr) & TRABALHO_DE_PR)


def implementacao_ativa(eventos):
    ultimo_pedido, ativa = None, True
    for evento in eventos:
        if evento["event"] != "labeled":
            continue
        marca = evento["label"]["name"]
        if marca == IMPLEMENTAR or marca in estado.PEDIDOS:
            ultimo_pedido = marca
        if marca == ATIVA:
            ativa = ultimo_pedido not in estado.PEDIDOS
    return ativa


def aguarda_diagnostico(comentarios, eventos):
    nossos = [(campos, item) for item in comentarios for campos, _ in recibo.lidos([item])]
    if not nossos:
        return False
    _, causa, _, travada, _ = nossos[-1][0]
    if unquote(causa) != diagnostico.SEM_COMMIT and travada != "sim":
        return False
    desde = nossos[-1][1]["created_at"]
    return not any(e["event"] == "labeled" and e["label"]["name"] == ATIVA and e["created_at"] > desde for e in eventos)


def ocupa_vaga(cliente, numero):
    eventos = cliente.todas(f"issues/{numero}/events")
    if not implementacao_ativa(eventos):
        return False
    return not aguarda_diagnostico(cliente.todas(f"issues/{numero}/comments"), eventos)


def pedidos(cliente, prs, ativas):
    ja_tem_pr = {int(ramo[1]) for pr in prs if (ramo := porteiro.RAMO.fullmatch(pr["head"]["ref"]))}
    candidatas = issues_com(cliente, ESPERA) | issues_com(cliente, IMPLEMENTAR)
    autorizada = pode_pedir(cliente)
    fila = []
    for numero, issue in candidatas.items():
        marcas = etiquetas(issue)
        if numero in ativas or numero in ja_tem_pr:
            registrar_fora(numero, "já está em implementação ou tem PR aberta")
            continue
        if not autorizada(issue["user"]):
            registrar_fora(numero, "quem abriu não tem escrita no repositório")
            continue
        eventos = cliente.todas(f"issues/{numero}/events")
        desde, ultima, anterior = historico(eventos, autorizada)
        if desde:
            fila.append(Pedido(numero, desde, marcas, issue.get("body") or "", ultima, anterior))
        else:
            registrar_fora(numero, "a etiqueta de pedido não veio de quem tem escrita")
    return sorted(fila, key=lambda p: (p.chegada, p.numero))


def esperando(cliente, pedido):
    if IMPLEMENTAR in pedido.etiquetas:
        return False
    comentarios = cliente.todas(f"issues/{pedido.numero}/comments")
    return recibo.em_espera(comentarios, datetime.datetime.now(datetime.UTC))


def registrar_fora(numero, motivo):
    print(f"Fila: #{numero} não ficou elegível: {' '.join(motivo.split())}")


def fora_por(cliente, escrita, pedido):
    if esperando(cliente, pedido):
        return "espera a hora marcada para tentar de novo"
    if falta := dependencia_de_pr.impedimento(pedido.corpo, lambda pr: cliente.pedir("GET", f"pulls/{pr}")):
        if falta.saida:
            liberacao.recusar(cliente, escrita, pedido.numero, falta)
        return falta.motivo
    bloqueios = cliente.todas(f"issues/{pedido.numero}/dependencies/blocked_by")
    abertas = [issue for issue in bloqueios if not liberacao.solta(cliente, issue)]
    if abertas:
        liberacao.avisar(cliente, escrita, pedido.numero, bloqueios)
        return "espera a dependência " + " ".join(f"#{issue.get('number', '?')}" for issue in abertas)
    if recusa := divisao.impedimento(cliente, pedido.corpo, pedido.numero, bloqueios):
        if recusa.saida:
            liberacao.recusar(cliente, escrita, pedido.numero, recusa)
        return recusa.motivo
    situacao = achado.na_fila(cliente, pedido)[0]
    return "" if situacao == achado.PRONTO else f"achado de PR em estado {situacao}"


def livres(cliente, fila, lugares, escrita=None):
    numeros = set()
    for pedido in fila:
        if parada := pedido.etiquetas & PARADAS:
            motivo = "parado por " + ", ".join(sorted(parada))
        elif len(numeros) >= lugares:
            motivo = "sem vaga"
        else:
            motivo = fora_por(cliente, escrita or cliente, pedido)
        if motivo:
            registrar_fora(pedido.numero, motivo)
        else:
            numeros.add(pedido.numero)
    return numeros


def criar_etiqueta(cliente):
    try:
        corpo = {"name": ESPERA, "color": "C2E0C6", "description": "Espera vaga ou dependência para implementar"}
        cliente.pedir("POST", "labels", corpo)
    except ErroDoGitHub as erro:
        if not isinstance(erro.__cause__, HTTPError) or erro.__cause__.code != 422:
            raise
        cliente.pedir("GET", f"labels/{ESPERA}")


def enfileirar(cliente, pedido):
    if ESPERA not in pedido.etiquetas:
        criar_etiqueta(cliente)
    estado.via_api(cliente.pedir, pedido.numero, pedido.etiquetas, ESPERA)


def promover(cliente, pedido):
    if IMPLEMENTAR in pedido.etiquetas:
        enfileirar(cliente, pedido)
    estado.via_api(cliente.pedir, pedido.numero, {ESPERA}, IMPLEMENTAR)


def atualizar(cliente, pedido):
    issue = cliente.pedir("GET", f"issues/{pedido.numero}")
    marcas = etiquetas(issue)
    return issue["state"] == "open" and marcas == pedido.etiquetas and ATIVA not in marcas


def admitir(cliente, escrita, pedido, elegivel):
    if not pedido or IMPLEMENTAR not in pedido.etiquetas or not atualizar(cliente, pedido):
        return False
    if not elegivel or pedido.numero not in livres(cliente, [pedido], 1, escrita):
        enfileirar(escrita, pedido)
        return False
    return True


def em_admissao(repo):
    caminho = f"repos/{rt.da_fabrica(repo)}/actions/workflows/agent-implement.yml/runs?event=issues"
    ocupadas = set()
    for status in ("requested", "waiting", "pending", "queued", "in_progress"):
        paginas = entrada.gh(f"{caminho}&status={status}&per_page=100", "--paginate", "--slurp")
        for pagina in paginas:
            ocupadas.update(item["display_title"] for item in pagina["workflow_runs"])
    return ocupadas


def ja_reposto(repo, pedido):
    if not pedido.anterior:
        return False
    fluxo = f"repos/{rt.da_fabrica(repo)}/actions/workflows/agent-implement.yml"
    caminho = f"{fluxo}/runs?event=issues&status=success"
    intervalo = quote(f"{pedido.anterior}..{pedido.ultima}", safe="")
    paginas = entrada.gh(f"{caminho}&created={intervalo}&per_page=100", "--paginate", "--slurp")
    return not any(
        item["display_title"] == f"Implementar issue #{pedido.numero}"
        and pedido.anterior <= item["created_at"] < pedido.ultima
        for pagina in paginas
        for item in pagina["workflow_runs"]
    )


def interromper(escrita, pedido, repo):
    rota = f"issues/{pedido.numero}"
    url = f"https://github.com/{rt.da_fabrica(repo)}/actions/runs/{os.environ['GITHUB_RUN_ID']}"
    motivo = "A admissão não começou nem após a reposição do pedido. O chief deve conferir a fila."
    escrita.pedir("POST", f"{rota}/comments", {"body": f"{motivo} [Conferência]({url}) <!-- factory:status -->"})
    estado.via_api(escrita.pedir, pedido.numero, pedido.etiquetas, estado.BLOQUEIO)


def recuperar(cliente, escrita, pedido, elegivel):
    if not atualizar(cliente, pedido):
        return
    if entrada.duplicada(cliente.repositorio, pedido.numero):
        return
    if ja_reposto(cliente.repositorio, pedido):
        interromper(escrita, pedido, cliente.repositorio)
    elif elegivel:
        promover(escrita, pedido)


def reconciliar(cliente, escrita, fila, repor_evento):
    limite = (datetime.datetime.now(datetime.UTC) - datetime.timedelta(minutes=2)).isoformat()
    consultar = repor_evento or any(p.numero in fila.elegiveis and IMPLEMENTAR not in p.etiquetas for p in fila.pedidos)
    ocupadas = em_admissao(cliente.repositorio) if consultar and fila.pedidos else set()
    for pedido in fila.pedidos:
        if pedido.etiquetas & PARADAS or f"Implementar issue #{pedido.numero}" in ocupadas:
            continue
        elegivel = pedido.numero in fila.elegiveis
        if IMPLEMENTAR not in pedido.etiquetas:
            if elegivel and atualizar(cliente, pedido):
                promover(escrita, pedido)
            continue
        if repor_evento and pedido.ultima < limite:
            recuperar(cliente, escrita, pedido, elegivel)


def main(ambiente, comando):
    cliente = Cliente(ambiente)
    if not ambiente.get("FILA_PAT"):
        raise SystemExit("FACTORY_PAT é necessário para promover pedidos e disparar a implementação.")
    escrita = Cliente({**ambiente, "GITHUB_TOKEN": ambiente["FILA_PAT"]})
    numero = int(ambiente["ISSUE_NUMBER"]) if comando == "admitir" else None
    ativas = issues_com(cliente, ATIVA)
    prs = prs_abertas(cliente, ambiente["BASE_REF"])
    fila = achado.descartar(cliente, escrita, pedidos(cliente, prs, ativas))
    implementacoes = sum(ocupa_vaga(cliente, n) for n in ativas) if fila else 0
    do_dia = functools.partial(sobra_do_dia, cliente, ambiente, prs)
    lugares, fechou = capacidade(sobras(implementacoes, pendentes(prs)), do_dia) if fila else (0, "")
    livres_agora = livres(cliente, fila, lugares, escrita)
    motivo = f" Fila fechada pelo {fechou}." if fechou else ""
    print(
        f"Fila: {len(fila)} pedidos, {implementacoes} implementações ativas, {lugares} vagas, {len(livres_agora)} elegíveis.{motivo}"
    )
    if numero is None:
        repor_evento = ambiente.get("GITHUB_EVENT_NAME") in ("schedule", "workflow_dispatch")
        reconciliar(cliente, escrita, Fila(fila, livres_agora), repor_evento)
        return
    pedido = next((p for p in fila if p.numero == numero), None)
    if admitir(cliente, escrita, pedido, numero in livres_agora):
        with open(ambiente["GITHUB_OUTPUT"], "a", encoding="utf-8") as saida:
            saida.write("liberado=sim\n")


if __name__ == "__main__":
    main(rt.entrar(os.environ), sys.argv[1])
