import contextlib
import os

from scripts.freios import execucao_da_pr

PEDIDO = "REPO_DE_TRABALHO"
DA_FABRICA = execucao_da_pr.DA_FABRICA
cliente_da_fabrica = execucao_da_pr.cliente_da_fabrica


def entrar(ambiente):
    trabalho = ambiente.get(PEDIDO)
    if trabalho and trabalho != ambiente.get("GITHUB_REPOSITORY"):
        ambiente.setdefault(DA_FABRICA, ambiente["GITHUB_REPOSITORY"])
        ambiente["GITHUB_REPOSITORY"] = ambiente["GH_REPO"] = trabalho
    return ambiente


def da_fabrica(repo, ambiente=None):
    return (os.environ if ambiente is None else ambiente).get(DA_FABRICA) or repo


def alvo_da_fabrica():
    repo = os.environ.get(DA_FABRICA)
    return ["--repo", repo] if repo else []


def caminho_da_fabrica():
    return f"repos/{da_fabrica('{owner}/{repo}')}"


@contextlib.contextmanager
def no_trabalho():
    fabrica = os.environ.pop(DA_FABRICA, None)
    try:
        yield
    finally:
        if fabrica is not None:
            os.environ[DA_FABRICA] = fabrica
