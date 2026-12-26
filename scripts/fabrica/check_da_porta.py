import json

from scripts.fabrica.comum import gh

NOME, APP_DO_ACTIONS = "Porta", 15368
VERDE, VERMELHO = "success", "failure"


def ultimos(repo, commit):
    paginas = gh(f"repos/{repo}/commits/{commit}/check-runs?per_page=100", "--paginate", "--slurp")
    por_nome = {}
    for um in sorted((um for pagina in paginas for um in pagina["check_runs"]), key=lambda um: um["id"]):
        if um["app"]["id"] == APP_DO_ACTIONS:
            por_nome[um["name"]] = um
    return por_nome


def gravar(repo, head, dado):
    velho = ultimos(repo, head).get(dado["name"])
    metodo, caminho = (
        ("PATCH", f"repos/{repo}/check-runs/{velho['id']}") if velho else ("POST", f"repos/{repo}/check-runs")
    )
    corpo = dado if velho else {**dado, "head_sha": head}
    gh(caminho, "--method", metodo, "--input", "-", entrada=json.dumps({"status": "completed", **corpo}))


def publicar(repo, head, corpo, parecer):
    conclusao, titulo = parecer
    gravar(
        repo,
        head,
        {"name": NOME, "conclusion": conclusao, "external_id": corpo, "output": {"title": titulo, "summary": titulo}},
    )


def aberta(repo, head, corpo):
    um = ultimos(repo, head).get(NOME)
    return bool(um) and um["conclusion"] == VERDE and um["external_id"] == corpo
