import datetime
import os
import sys
from typing import NamedTuple
from urllib.error import HTTPError
from urllib.parse import quote

from scripts.fabrica import achado, entrada, porteiro
from scripts.freios.github_api import Cliente, ErroDoGitHub

IMPLEMENTAR = "agent:implement"
ESPERA = "agent:queued"
ATIVA = "agent:in-progress"
TRABALHO_DE_PR = {IMPLEMENTAR, ATIVA, "agent:review"}
MAX_IMPLEMENTACOES = 3
MAX_PRS_PENDENTES = 6


class Pedido(NamedTuple):
    numero: int
    chegada: str
    etiquetas: frozenset
    corpo: str = ""
    ultima: str = ""


class Fila(NamedTuple):
    pedidos: list[Pedido]
    elegiveis: set[int]


def etiquetas(item):
    return frozenset(marca["name"] for marca in item["labels"])


def vagas(ativas, pendentes, prioritarias):
    return max(0, min(MAX_IMPLEMENTACOES - ativas - prioritarias, MAX_PRS_PENDENTES - pendentes - ativas))


def chegada(eventos, pode_pedir):
    marcas = {}
    desde = None
    for evento in eventos:
        acao, marca = evento["event"], (evento.get("label") or {}).get("name")
        if marca not in (IMPLEMENTAR, ESPERA):
            continue
        if acao == "labeled":
            if not marcas:
                desde = evento["created_at"]
            marcas[marca] = evento["actor"]
        elif acao == "unlabeled":
            marcas.pop(marca, None)
    return desde if marcas and all(pode_pedir(pessoa) for pessoa in marcas.values()) else None


def pressao(prs, ativas, conserto_ligado):
    com_vez = TRABALHO_DE_PR if conserto_ligado else TRABALHO_DE_PR - {IMPLEMENTAR}
    trabalho = [etiquetas(pr) & TRABALHO_DE_PR for pr in prs]
    return vagas(ativas, sum(map(bool, trabalho)), sum(bool(marcas & com_vez) for marcas in trabalho))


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


def issues_com(cliente, marca):
    caminho = f"repos/{cliente.repositorio}/issues?state=open&labels={marca}&per_page=100"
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
        if marca in (IMPLEMENTAR, "agent:explore"):
            ultimo_pedido = marca
        if marca == ATIVA:
            ativa = ultimo_pedido != "agent:explore"
    return ativa


def pedidos(cliente, prs, ativas):
    ja_tem_pr = {int(ramo[1]) for pr in prs if (ramo := porteiro.RAMO.fullmatch(pr["head"]["ref"]))}
    candidatas = issues_com(cliente, ESPERA) | issues_com(cliente, IMPLEMENTAR)
    autorizada = pode_pedir(cliente)
    fila = []
    for numero, issue in candidatas.items():
        marcas = etiquetas(issue)
        if numero in ativas or numero in ja_tem_pr or not autorizada(issue["user"]):
            continue
        eventos = cliente.todas(f"issues/{numero}/events")
        desde = chegada(eventos, autorizada)
        if desde:
            altas = (e["created_at"] for e in eventos if e["event"] == "labeled" and e["label"]["name"] == IMPLEMENTAR)
            ultima = max(altas, default=desde)
            fila.append(Pedido(numero, desde, marcas, issue.get("body") or "", ultima))
    return sorted(fila, key=lambda p: (p.chegada, p.numero))


def livres(cliente, fila, lugares):
    numeros = set()
    for pedido in fila:
        if len(numeros) >= lugares:
            break
        bloqueios = cliente.todas(f"issues/{pedido.numero}/dependencies/blocked_by")
        soltas = all(issue["state"] == "closed" for issue in bloqueios)
        if soltas and achado.na_fila(cliente, pedido)[0] == achado.PRONTO:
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
        cliente.pedir("POST", f"issues/{pedido.numero}/labels", {"labels": [ESPERA]})
    if IMPLEMENTAR in pedido.etiquetas:
        cliente.pedir("DELETE", f"issues/{pedido.numero}/labels/{IMPLEMENTAR}")


def promover(cliente, pedido):
    enfileirar(cliente, pedido)
    cliente.pedir("POST", f"issues/{pedido.numero}/labels", {"labels": [IMPLEMENTAR]})
    if IMPLEMENTAR not in pedido.etiquetas:
        cliente.pedir("DELETE", f"issues/{pedido.numero}/labels/{ESPERA}")


def atualizar(cliente, pedido):
    issue = cliente.pedir("GET", f"issues/{pedido.numero}")
    marcas = etiquetas(issue)
    return issue["state"] == "open" and marcas == pedido.etiquetas and ATIVA not in marcas


def admitir(cliente, escrita, pedido, elegivel):
    if not pedido or IMPLEMENTAR not in pedido.etiquetas or not atualizar(cliente, pedido):
        return False
    if not elegivel or pedido.numero not in livres(cliente, [pedido], 1):
        enfileirar(escrita, pedido)
        return False
    return True


def em_admissao(repo):
    caminho = f"repos/{repo}/actions/workflows/agent-implement.yml/runs?event=issues"
    ocupadas = set()
    for estado in ("requested", "waiting", "pending", "queued", "in_progress"):
        paginas = entrada.gh(f"{caminho}&status={estado}&per_page=100", "--paginate", "--slurp")
        for pagina in paginas:
            ocupadas.update(item["display_title"] for item in pagina["workflow_runs"])
    return ocupadas


def interromper(escrita, numero, repo):
    rota = f"issues/{numero}"
    url = f"https://github.com/{repo}/actions/runs/{os.environ['GITHUB_RUN_ID']}"
    motivo = "A admissão não começou nem após a reposição do pedido. O chief deve conferir a fila."
    escrita.pedir("POST", f"{rota}/comments", {"body": f"{motivo} [Conferência]({url}) <!-- factory:status -->"})
    escrita.pedir("POST", f"{rota}/labels", {"labels": ["agent:blocked"]})
    for marca in (IMPLEMENTAR, ESPERA):
        escrita.pedir("DELETE", f"{rota}/labels/{marca}")


def recuperar(cliente, escrita, pedido, elegivel):
    if not atualizar(cliente, pedido):
        return
    if entrada.duplicada(cliente.repositorio, pedido.numero):
        return
    if ESPERA in pedido.etiquetas:
        interromper(escrita, pedido.numero, cliente.repositorio)
    elif elegivel:
        promover(escrita, pedido)


def reconciliar(cliente, escrita, fila, repor_evento):
    limite = (datetime.datetime.now(datetime.UTC) - datetime.timedelta(minutes=2)).isoformat()
    conferir = repor_evento and any(IMPLEMENTAR in p.etiquetas and p.ultima < limite for p in fila.pedidos)
    ocupadas = em_admissao(cliente.repositorio) if conferir else set()
    for pedido in fila.pedidos:
        if pedido.etiquetas & {"agent:blocked", "needs-a-human"}:
            continue
        elegivel = pedido.numero in fila.elegiveis
        if IMPLEMENTAR not in pedido.etiquetas:
            if elegivel and atualizar(cliente, pedido):
                promover(escrita, pedido)
            continue
        if repor_evento and pedido.ultima < limite and f"Implementar issue #{pedido.numero}" not in ocupadas:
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
    implementacoes = sum(implementacao_ativa(cliente.todas(f"issues/{n}/events")) for n in ativas) if fila else 0
    conserto_ligado = ambiente.get("FABRICA_REVISAO") == porteiro.LIGADA
    lugares = pressao(prs, implementacoes, conserto_ligado) if fila else 0
    if numero is None and lugares:
        teto = porteiro.numero_do_teto(ambiente.get("FABRICA_TETO"))
        usadas = entrada.execucoes_de_hoje(cliente.repositorio, fila_ligada=True)
        lugares = min(lugares, max(0, teto - usadas))
    livres_agora = livres(cliente, fila, lugares)
    print(
        f"Fila: {len(fila)} pedidos, {implementacoes} implementações ativas, {lugares} vagas, {len(livres_agora)} elegíveis."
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
    main(os.environ, sys.argv[1])
