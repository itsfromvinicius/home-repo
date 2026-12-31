import json
import posixpath
import re
from pathlib import Path

from scripts.fabrica.agente import PERMISSOES
from scripts.freios.segredo import achar_na_linha

PASTAS_VEDADAS = tuple(json.loads(Path(__file__).with_name("pastas_vedadas.json").read_text(encoding="utf-8")))
LINHA_ONDE = re.compile(r"(?mi)^[ \t*+-]*onde[ \t*]*:(.*)$")
CAMINHO = re.compile(r"[\w./-]+")
ANTES_DO_CAMINHO = re.compile(r"^(?:.*/(?:blob|tree)/[^/]+/|(?:\./|/)+)")

DE_ISSUE = ("agent:implement", "agent:explore", "agent:research", "agent:spec")
DE_PR = ("agent:review", "agent:implement")
RAMO = re.compile(r"agent/issue-([0-9]+)-[0-9]+")
LIGADA = "ligada"
CREW = ("scripts/crew_", "scripts/crew.py")
CREW_MANUAL = (
    "scripts/crew_mesclar.py",
    "scripts/crew_ciclo_recursos.py",
    "scripts/crew_cota_inline.py",
)
RESERVADOS = CREW_MANUAL + (
    "scripts/freios/",
    "scripts/mutar/",
    "scripts/__init__.py",
    "scripts/pessoal.py",
    "docs/agents/",
    "docs/freios.md",
    "docs/outros-repos.md",
    "docs/post-do-x.md",
)
DA_FABRICA = (
    CREW_MANUAL
    + PASTAS_VEDADAS
    + (
        ".agents/skills/",
        ".pi/",
        ".sandcastle/",
        "scripts/fabrica/",
        "scripts/video/requirements-montar.txt",
        ".claude/",
        ".mcp.json",
        ".npmrc",
        "tsconfig.json",
        "node_modules/",
        "agent-browser.json",
    )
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


def caminhos_do_onde(corpo):
    for linha in LINHA_ONDE.findall(corpo or ""):
        for trecho in CAMINHO.findall(linha.replace("\\", "/")):
            relativo = ANTES_DO_CAMINHO.sub("", trecho)
            yield posixpath.normpath("/" + relativo).lstrip("/").rstrip(".")


def onde_vedado(corpo):
    for nome in caminhos_do_onde(corpo):
        for pasta in PASTAS_VEDADAS:
            if f"{nome.lower()}/".startswith(pasta):
                caminho = pasta if achar_na_linha(nome) else nome
                return (
                    f"`Onde: {caminho}` está em pasta vedada ao implementador "
                    f"(regra: ele não altera `{pasta}`); destino: agente da VPS"
                )
    return None


def do_repositorio(pr, repositorio):
    origem = (pr["head"].get("repo") or {}).get("full_name") or ""
    return origem.lower() == repositorio.lower()


def da_pr(evento, repositorio):
    pr = evento["pull_request"]
    if pr["state"] != "open":
        return "a PR não está aberta"
    if not do_repositorio(pr, repositorio):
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


def da_implementacao(pr, repo, ler):
    if not da_fabrica(pr, repo):
        return False
    origem = ler("actions/runs/" + pr["head"]["ref"].rsplit("-", 1)[1])
    return origem["path"] == ".github/workflows/agent-implement.yml" and origem["event"] == "issues"


def parada(pr):
    return any(item["name"] in ("agent:blocked", "needs-a-human") for item in pr.get("labels", []))


def no_laco(pr, repo):
    fora = da_pr({"pull_request": pr, "repository": pr["base"]["repo"]}, repo)
    return not fora and not pr["draft"] and not parada(pr)


def crew_que_pede_origem(nomes, ramo_do_repo):
    liberado = "scripts/crew_" if ramo_do_repo else ()
    baixos = ((nome, nome.lower()) for nome in nomes)
    return next((nome for nome, baixo in baixos if baixo.startswith(CREW) and not baixo.startswith(liberado)), None)


def imagem_de_guia(baixo):
    return baixo.startswith("docs/agents/") and baixo.endswith((".png", ".jpg", ".webp"))


def reservado(nome, conserto):
    baixo = nome.lower()
    regras = {"agents.md", "claude.md", "coding_standards.md", ".gitattributes"}
    if conserto:
        return baixo.startswith(DA_FABRICA) or baixo.split("/")[-1] in regras
    return (
        not nome.startswith(("scripts/", "docs/"))
        or (baixo.startswith(RESERVADOS) and not imagem_de_guia(baixo))
        or baixo.split("/")[-1] in regras | {"skill.md", "contributing.md"}
    )


def dos_arquivos(arquivos, confirmar_origem=None, *, conserto=False, ramo_do_repo=False):
    return protegidos(arquivos, confirmar_origem, conserto=True, ramo_do_repo=ramo_do_repo) if conserto else None


def protegidos(arquivos, confirmar_origem=None, *, conserto=False, ramo_do_repo=False):
    if len(arquivos) >= LISTA_CHEIA:
        return "a PR tem arquivos demais para conferir; a revisão é manual"
    nomes = [nome for um in arquivos for nome in (um["filename"], um.get("previous_filename")) if nome]
    for nome in nomes:
        if reservado(nome, conserto):
            return f"a PR mexe na própria Fábrica; a revisão é manual: {caminho_seguro(nome)}"
    arquivo = crew_que_pede_origem(nomes, ramo_do_repo and not conserto)
    if arquivo and not (confirmar_origem and confirmar_origem()):
        return f"fora da Fábrica a revisão do crew é manual: {caminho_seguro(arquivo)}"
    return None


def caminho_seguro(nome):
    return re.sub(r"[^\w./ -]", "_", nome)


def do_pedido(evento, repositorio):
    rotulo = evento["label"]["name"] if evento.get("action") == "labeled" else None
    if rotulo in DE_ISSUE and "issue" in evento:
        return da_issue(evento)
    if rotulo in DE_PR and "pull_request" in evento:
        return da_pr(evento, repositorio)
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
