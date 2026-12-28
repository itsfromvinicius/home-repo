import re

from scripts.fabrica.agente import PERMISSOES

DE_ISSUE = ("agent:implement", "agent:explore")
DE_PR = ("agent:review", "agent:implement")
RAMO = re.compile(r"agent/issue-([0-9]+)-[0-9]+")
LIGADA = "ligada"
DA_FABRICA = (
    "scripts/crew_",
    "scripts/crew.py",
    ".agents/skills/",
    ".pi/",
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
LISTA_CHEIA = 3000
TETO_POR_DIA = 20


def numero_do_teto(texto):
    return int(texto) if re.fullmatch(r"[0-9]{1,3}", texto or "") else TETO_POR_DIA


def da_issue(evento):
    issue = evento["issue"]
    if issue["state"] != "open" or issue.get("pull_request"):
        return "a issue não está aberta"
    return None


def da_pr(evento, repositorio):
    pr = evento["pull_request"]
    origem = ((pr["head"].get("repo") or {}).get("full_name") or "").lower()
    if pr["state"] != "open":
        return "a PR não está aberta"
    if origem != repositorio.lower():
        return "a PR vem de um fork"
    if pr["base"]["ref"] != evento["repository"]["default_branch"]:
        return "a PR não aponta para a branch principal"
    return None


def da_fabrica(pr, repo):
    ramo = pr["head"].get("ref", "")
    if not RAMO.fullmatch(ramo) or pr["head"]["repo"]["full_name"] != repo:
        return False
    url = f"https://github.com/{repo}/actions/runs/{ramo.rsplit('-', 1)[1]}"
    return f"Built unattended by [this run]({url})." in (pr.get("body") or "").splitlines()


def so_da_fabrica(rotulo, pr):
    if rotulo == "agent:implement" and not da_fabrica(pr, pr["head"]["repo"]["full_name"]):
        return "a Fábrica só conserta PR que ela mesma abriu"
    return None


def conserto_em_rascunho(rotulo, pr):
    if rotulo == "agent:implement" and pr.get("draft"):
        return "tire a PR do rascunho antes de etiquetar"
    return None


def dos_arquivos(arquivos):
    if len(arquivos) >= LISTA_CHEIA:
        return "a PR tem arquivos demais para conferir; a revisão é manual"
    nomes = [nome for um in arquivos for nome in (um["filename"], um.get("previous_filename")) if nome]
    regras = {"agents.md", "claude.md", "coding_standards.md", ".gitattributes"}
    baixos = [nome.lower() for nome in nomes]
    if any(nome.startswith(DA_FABRICA) or nome.split("/")[-1] in regras for nome in baixos):
        return "a PR mexe na própria Fábrica; a revisão é manual"
    return None


def do_pedido(evento, repositorio):
    rotulo = evento["label"]["name"] if evento.get("action") == "labeled" else None
    if rotulo in DE_ISSUE and "issue" in evento:
        return da_issue(evento)
    if rotulo in DE_PR and "pull_request" in evento:
        pr = evento["pull_request"]
        return da_pr(evento, repositorio) or so_da_fabrica(rotulo, pr) or conserto_em_rascunho(rotulo, pr)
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
    motivo = do_pedido(evento, repositorio)
    if motivo:
        return motivo
    teto = numero_do_teto(uso["teto"])
    return f"o teto de {teto} execuções por dia acabou" if uso["hoje"] > teto else None
