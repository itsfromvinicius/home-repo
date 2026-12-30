import os
import sys
from typing import NamedTuple
from urllib.error import HTTPError
from urllib.parse import quote

from scripts.fabrica import achado, entrada, laco, passo, porteiro
from scripts.freios.github_api import Cliente, ErroDoGitHub, corpos_em_ordem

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


def aguardam_pessoa(cliente, pr):
    if pr["draft"] or etiquetas(pr) & TRABALHO_DE_PR:
        return False
    atual = cliente.pedir("GET", f"pulls/{pr['number']}")
    if atual["head"]["sha"] != pr["head"]["sha"] or atual["mergeable_state"] not in ("clean", "blocked"):
        return False
    head = atual["head"]["sha"]
    checks = cliente.pedir("GET", f"commits/{head}/check-runs?per_page=100")
    if checks["total_count"] > len(checks["check_runs"]):
        return False
    if not all(como == laco.VERDE for como in laco.situacoes(checks["check_runs"]).values()):
        return False
    numero = pr["number"]
    registros = cliente.todas(f"issues/{numero}/comments") + cliente.todas(f"pulls/{numero}/reviews")
    return passo.veredito_do_head(corpos_em_ordem(registros), head) == laco.LIMPO


def pressao(cliente, prs, ativas, conserto_ligado):
    com_vez = TRABALHO_DE_PR if conserto_ligado else TRABALHO_DE_PR - {IMPLEMENTAR}
    prioritarias = sum(bool(etiquetas(pr) & com_vez) for pr in prs)
    pendentes = 0
    for pr in prs:
        if not aguardam_pessoa(cliente, pr):
            pendentes += 1
            if pendentes >= MAX_PRS_PENDENTES:
                break
    return vagas(ativas, pendentes, prioritarias)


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
    return porteiro.da_fabrica(pr, repo) or bool(etiquetas(pr) & (TRABALHO_DE_PR | {"agent:loop"}))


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
        desde = chegada(cliente.todas(f"issues/{numero}/events"), autorizada)
        if desde:
            fila.append(Pedido(numero, desde, marcas, issue.get("body") or ""))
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


def reconciliar(cliente, escrita, fila, repor_evento):
    for pedido in fila.pedidos:
        elegivel = pedido.numero in fila.elegiveis
        if not atualizar(cliente, pedido):
            continue
        if not elegivel:
            enfileirar(escrita, pedido)
        elif repor_evento or IMPLEMENTAR not in pedido.etiquetas:
            promover(escrita, pedido)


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
    lugares = pressao(cliente, prs, implementacoes, conserto_ligado) if fila else 0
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
