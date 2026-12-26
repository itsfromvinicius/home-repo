import re

from scripts.fabrica.agente import PERMISSOES

DE_ISSUE = ("agent:implement", "agent:explore")
DE_PR = "agent:review"
REVISOR_DO_MODELO = ".github/workflows/agent-review.yml"
BLOQUEADA = "agent:blocked"
LIGADA = "ligada"
DA_FABRICA = (
    ".github/",
    ".sandcastle/",
    "scripts/fabrica/",
    "scripts/freios/",
    "scripts/video/requirements-montar.txt",
    ".githooks/",
    ".claude/",
    ".mcp.json",
    ".npmrc",
    "tsconfig.json",
    "node_modules/",
    "agent-browser.json",
)
RECUSADO = re.compile(r"Recusado: (.{1,300})\.")
LISTA_CHEIA = 3000
TETO_POR_DIA = 20


def numero_do_teto(texto):
    return int(texto) if re.fullmatch(r"[0-9]{1,3}", texto or "") else TETO_POR_DIA


def do_teto(uso):
    teto = numero_do_teto(uso["teto"])
    return f"o teto de {teto} execuções por dia acabou" if uso["hoje"] > teto else None


def da_issue(evento):
    issue = evento["issue"]
    if issue["state"] != "open" or issue.get("pull_request"):
        return "a issue não está aberta"
    return None


def pr_da_casa(pr, repositorio, principal):
    origem = ((pr["head"].get("repo") or {}).get("full_name") or "").lower()
    if pr["state"] != "open":
        return "a PR não está aberta"
    if origem != repositorio.lower():
        return "a PR vem de um fork"
    if pr["base"]["ref"] != principal:
        return "a PR não aponta para a branch principal"
    return None


def da_pr(pr, repositorio, principal):
    if BLOQUEADA in {rotulo["name"] for rotulo in pr["labels"]}:
        return "a PR está bloqueada e espera gente"
    return pr_da_casa(pr, repositorio, principal)


def da_execucao(corrida, repositorio):
    origem = ((corrida.get("head_repository") or {}).get("full_name") or "").lower()
    if corrida["path"] != REVISOR_DO_MODELO or corrida["event"] != "pull_request":
        return "quem terminou não foi a revisão do modelo"
    if corrida["conclusion"] not in ("success", "failure"):
        return "a revisão do modelo não terminou bem"
    return "a execução vem de um fork" if origem != repositorio.lower() else None


def da_revisao(conclusao, trabalhos, avisos):
    if conclusao == "success" and [
        trabalho["conclusion"] for trabalho in trabalhos if trabalho["name"] == "review"
    ] == ["success"]:
        return None
    ditos = [dito.group(1) for dito in map(RECUSADO.fullmatch, avisos) if dito]
    return ditos[0] if ditos else "a primeira revisão não rodou até o fim"


def dos_arquivos(arquivos):
    if len(arquivos) >= LISTA_CHEIA:
        return "a PR tem arquivos demais para conferir; a revisão é manual"
    nomes = [nome for um in arquivos for nome in (um["filename"], um.get("previous_filename")) if nome]
    if any(nome.lower().startswith(DA_FABRICA) for nome in nomes):
        return "a PR mexe na própria Fábrica; a revisão é manual"
    return None


def do_pedido(evento, repositorio):
    rotulo = evento["label"]["name"] if evento.get("action") == "labeled" else None
    if rotulo in DE_ISSUE and "issue" in evento:
        return da_issue(evento)
    if rotulo == DE_PR and "pull_request" in evento:
        return pr_da_casa(evento["pull_request"], repositorio, evento["repository"]["default_branch"])
    return "a etiqueta não chama agente"


def recusa(evento, repositorio, permissoes, uso):
    if uso["estado"] != LIGADA:
        return "a Fábrica está desligada"
    if uso.get("tentativa", "1") != "1":
        return "execução repetida não vale; ponha a etiqueta de novo"
    if permissoes["quem_etiquetou"] not in PERMISSOES:
        return "quem pôs a etiqueta não tem escrita no repositório"
    if permissoes["autor"] not in PERMISSOES:
        return "quem escreveu a issue ou a PR não tem escrita no repositório"
    return do_pedido(evento, repositorio) or do_teto(uso)


def de_quem_pediu(permissao, uso):
    if uso["estado"] != LIGADA:
        return "a Fábrica está desligada"
    if permissao not in PERMISSOES:
        return "quem pediu a revisão não tem escrita no repositório"
    return do_teto(uso)
