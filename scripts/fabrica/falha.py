import re

from scripts.fabrica.comum import gh, texto

BOAS = ("success", "skipped", "neutral")
MAQUINA, FILA, DEFEITO = "máquina", "fila", "defeito"
RESUMO, MAXIMO_POR_TRABALHO, REPETICOES = "Freios", 10_000, 2
PREPARO = re.compile(r"Set up |Initialize |Run actions/|Post |Complete |Instalar ")
REDE = re.compile(
    r"ECONNRESET|ETIMEDOUT|EAI_AGAIN|Could not resolve host|Temporary failure in name resolution|Connection (?:reset|timed out)|"
    r"received a shutdown signal|lost communication|No space left on device|HTTP(?: error)? (?:429|50[0234])|rate limit exceeded",
    re.IGNORECASE,
)
HORA = re.compile(r"(?m)^\ufeff?\d{4}-\d\d-\d\dT[\d:.]+Z ?")
COR = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-Z\\^_])")
FREIO = re.compile(r"(?m)^✗ (\w+):")


def trabalhos(repo, corrida):
    ruins = [
        um
        for um in gh(f"repos/{repo}/actions/runs/{corrida}/jobs?per_page=100")["jobs"]
        if um["conclusion"] not in BOAS
    ]
    return [um for um in ruins if um["name"] != RESUMO] or ruins


def fim_do_log(repo, trabalho):
    limpo = COR.sub("", HORA.sub("", texto(f"repos/{repo}/actions/jobs/{trabalho['id']}/logs")))
    ate = limpo.rfind("##[error]")
    return limpo[: ate + 300 if ate >= 0 else None][-MAXIMO_POR_TRABALHO:]


def classe(trabalho, log):
    passo = next((um["name"] for um in trabalho["steps"] if um["conclusion"] not in BOAS), "Set up job")
    if trabalho["conclusion"] != "failure" or PREPARO.match(passo) or REDE.search(log):
        return MAQUINA
    return FILA if set(FREIO.findall(log)) == {"autoria"} else DEFEITO


def ler(repo, corrida):
    lidos = [(um, fim_do_log(repo, um) if um["conclusion"] == "failure" else "") for um in trabalhos(repo, corrida)]
    classes = {classe(um, log) for um, log in lidos}
    pior = next((nome for nome in (DEFEITO, FILA) if nome in classes), MAQUINA)
    return pior, "\n\n".join(f"## {um['name']}\n\n{log}" for um, log in lidos)


def repetir(repo, corrida):
    gh(f"repos/{repo}/actions/runs/{corrida}/rerun-failed-jobs", "--method", "POST")
