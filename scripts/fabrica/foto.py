import re

from scripts.fabrica.comum import gh

TELA = re.compile(r"\.(?:html?|css|scss|svg|jsx|tsx|vue|svelte|[cm]?js)\Z", re.IGNORECASE)
SEM_TELA = re.compile(
    r"(?:\A|/)(?:node_modules|freios|e2e|testes?|dados_de_teste)/|(?:\A|/)test_|\.(?:test|spec|config)\.[cm]?js\Z"
)


def muda_a_tela(arquivos):
    return any(TELA.search(nome) and not SEM_TELA.search(nome) for nome in arquivos if nome)


def tem(repo, corrida, head):
    guardados = gh(f"repos/{repo}/actions/runs/{corrida}/artifacts?per_page=100")["artifacts"]
    return any(um["name"] == f"foto-{head}" and um["size_in_bytes"] > 0 and not um["expired"] for um in guardados)


def falta(repo, corrida, head, arquivos):
    return muda_a_tela(arquivos) and not tem(repo, corrida, head)
