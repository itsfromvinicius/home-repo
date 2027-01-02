import os
import posixpath
import sys
from pathlib import Path
from urllib.parse import quote

from scripts.freios.github_api import Cliente, ErroDoGitHub

PASTA = ".github/workflows/"
ACOES = ".github/actions/"
FLUXOS = (PASTA, ACOES)
SO_NA_PRINCIPAL = {"issues", "issue_comment", "repository_dispatch", "schedule", "workflow_run"}
CAMPOS = {"name", "run-name", "on", "env", "defaults", "concurrency", "permissions", "jobs"}


def pasta_trocada(nome):
    return any(pasta.startswith(f"{posixpath.normpath(nome).lower()}/") for pasta in FLUXOS)


def e_fluxo(nome):
    return posixpath.normpath(nome).lower().startswith(FLUXOS) or pasta_trocada(nome)


def abertos(ambiente=None):
    return (os.environ if ambiente is None else ambiente).get("FLUXOS_ABERTOS") == "sim"


def alcancam(ambiente=None):
    ambiente = os.environ if ambiente is None else ambiente
    return abertos(ambiente) if "FLUXOS_ABERTOS" in ambiente else bool(ambiente.get("FABRICA_AMBIENTE"))


def fora_do_alcance(nomes):
    return any(map(e_fluxo, nomes)) and not alcancam()


def por_que_fechados(ambiente, cliente):
    nome = ambiente.get("FABRICA_AMBIENTE")
    if not nome:
        return "a variável FABRICA_AMBIENTE está vazia"
    if ambiente.get("CHAVE_NO_REPOSITORIO") != "nao":
        return "as chaves ainda existem fora do environment"
    rota = f"environments/{quote(nome, safe='')}"
    try:
        politica = cliente.pedir("GET", rota).get("deployment_branch_policy")
        if politica != {"protected_branches": False, "custom_branch_policies": True}:
            return "o environment não limita os ramos"
        regras = cliente.pedir("GET", f"{rota}/deployment-branch-policies?per_page=100")
    except ErroDoGitHub:
        return "não consegui ler o environment"
    aceitos = [(regra["name"], regra.get("type")) for regra in regras["branch_policies"]]
    if regras["total_count"] != 1 or aceitos != [("main", "branch")]:
        return "o environment aceita mais do que o ramo main"
    return None


def eventos(valor):
    if isinstance(valor, str):
        return {valor}
    return set(valor) if isinstance(valor, (list, dict)) else set()


def so_le(permissoes):
    if isinstance(permissoes, dict):
        return all(valor in ("read", "none") for valor in permissoes.values())
    return permissoes == "read-all"


def minusculas(campos):
    return all(isinstance(campo, str) and campo == campo.lower() for campo in campos)


def trabalho_so_le(job, geral):
    if not isinstance(job, dict) or not minusculas(job) or "uses" in job:
        return False
    return so_le(job.get("permissions", geral))


def pede_escrita_no_ramo(texto):
    try:
        import yaml  # noqa: PLC0415
    except ImportError:
        return True
    try:
        dados = yaml.safe_load(texto)
    except (yaml.YAMLError, ValueError, RecursionError):
        return True
    if not isinstance(dados, dict):
        return True
    campos = {"on" if campo is True else campo for campo in dados}
    gatilhos = eventos(dados.get("on", dados.get(True)))
    if not campos <= CAMPOS or not gatilhos:
        return True
    if gatilhos <= SO_NA_PRINCIPAL:
        return False
    geral, jobs = dados.get("permissions"), dados.get("jobs")
    if not isinstance(jobs, dict) or not jobs or ("permissions" in dados and not so_le(geral)):
        return True
    return not all(trabalho_so_le(job, geral) for job in jobs.values())


def perigosos(nomes, ler):
    yield from filter(pasta_trocada, nomes)
    acao_mudou = any(posixpath.normpath(nome).lower().startswith(ACOES) for nome in nomes)
    for nome, texto in ler().items():
        mudou = nome in nomes
        usa_acao = acao_mudou and (texto is None or "uses" in texto and "./" in texto)
        if (mudou or usa_acao) and (texto is None or pede_escrita_no_ramo(texto)):
            yield nome


def recusados(nomes, ler, ambiente=None):
    tocados = [nome for nome in nomes if e_fluxo(nome)]
    if not tocados or not abertos(ambiente):
        return tocados
    return list(perigosos(tocados, ler))


def main(ambiente):
    motivo = por_que_fechados(ambiente, Cliente(ambiente))
    print(f"::notice::Fluxos fechados aos robôs: {motivo}" if motivo else "Fluxos abertos aos robôs")
    with Path(ambiente["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as saida:
        saida.write(f"abertos={'' if motivo else 'sim'}\n")


if __name__ == "__main__":
    sys.exit(main(dict(os.environ)))
