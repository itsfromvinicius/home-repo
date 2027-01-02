import os

PEDIDO = "REPO_DE_TRABALHO"
DA_FABRICA = "FABRICA_REPO"


def entrar(ambiente):
    trabalho = ambiente.get(PEDIDO)
    if trabalho and trabalho != ambiente.get("GITHUB_REPOSITORY"):
        ambiente.setdefault(DA_FABRICA, ambiente["GITHUB_REPOSITORY"])
        ambiente["GITHUB_REPOSITORY"] = ambiente["GH_REPO"] = trabalho
    return ambiente


def da_fabrica(repo, ambiente=None):
    return (os.environ if ambiente is None else ambiente).get(DA_FABRICA) or repo


def cliente_da_fabrica(cliente):
    repo = os.environ.get(DA_FABRICA)
    return cliente.em(repo) if repo and repo != cliente.repositorio else cliente


def alvo_da_fabrica():
    repo = os.environ.get(DA_FABRICA)
    return ["--repo", repo] if repo else []


def caminho_da_fabrica():
    return f"repos/{da_fabrica('{owner}/{repo}')}"
