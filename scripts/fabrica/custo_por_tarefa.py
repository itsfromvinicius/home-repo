import io
import json
import re
import subprocess
import zipfile

from scripts.freios.instalar import Falha

CONTADORES = ("entrada", "cache_escrito", "cache_lido", "saida", "tabela_microusd")
ARTEFATO = re.compile(r"fabrica-[a-z-]+-(\d+)-\d+")
RAMO = re.compile(r"agent/issue-(\d+)-")
MAIOR_PACOTE = 65_536
SEM_TAREFA = "sem tarefa"


def baixar_do_github(caminho):
    feito = subprocess.run(["gh", "api", caminho], capture_output=True, check=False)
    if feito.returncode != 0:
        raise Falha(f"não baixei {caminho}: {feito.stderr.decode(errors='replace').strip()}")
    return feito.stdout


def metricas_do_pacote(conteudo):
    try:
        with zipfile.ZipFile(io.BytesIO(conteudo)) as pacote:
            nomes = [um for um in pacote.infolist() if um.filename.endswith(".json") and um.file_size <= MAIOR_PACOTE]
            metricas = json.loads(pacote.read(nomes[0]))["metricas"] if len(nomes) == 1 else {}
    except (zipfile.BadZipFile, ValueError, KeyError, TypeError):
        return {}
    return metricas if isinstance(metricas, dict) else {}


def inteiro(valor):
    return valor if type(valor) is int and valor >= 0 else None


def artefatos_das_execucoes(ler, repo, desde, execucoes):
    procuradas = {um["id"] for um in execucoes}
    achados, pagina = {}, 1
    while True:
        itens = ler(f"repos/{repo}/actions/artifacts?per_page=100&page={pagina}")["artifacts"]
        for um in itens:
            nome = ARTEFATO.fullmatch(um["name"])
            if nome and int(nome[1]) in procuradas:
                achados[um["id"]] = um
        if len(itens) < 100 or itens[-1]["created_at"] < desde:
            return list(achados.values())
        pagina += 1


def ler_metricas(repo, artefato, baixar):
    if artefato.get("expired"):
        return {}
    try:
        return metricas_do_pacote(baixar(f"repos/{repo}/actions/artifacts/{artefato['id']}/zip"))
    except Falha:
        return {}


def tarefa_da_pr(ler, repo, numero):
    head = ler(f"repos/{repo}/pulls/{numero}")["head"]
    daqui = (head.get("repo") or {}).get("full_name") == repo
    ramo = RAMO.match(head["ref"]) if daqui else None
    return f"#{ramo[1]}" if ramo else f"PR #{numero}"


def tarefa_de(ler, repo, metricas, das_prs):
    if inteiro(metricas.get("issue")):
        return f"#{metricas['issue']}"
    pr = inteiro(metricas.get("pr"))
    if not pr:
        return SEM_TAREFA
    if pr not in das_prs:
        das_prs[pr] = tarefa_da_pr(ler, repo, pr)
    return das_prs[pr]


def somar_tarefa(tarefa, leituras):
    linha = {"tarefa": tarefa, "execucoes": len(leituras)}
    linha["sem_leitura"] = sum(any(inteiro(um.get(k)) is None for k in CONTADORES) for um in leituras)
    for contador in CONTADORES:
        lidos = [valor for valor in (inteiro(um.get(contador)) for um in leituras) if valor is not None]
        linha[contador] = sum(lidos) if lidos else None
    return linha


def por_tarefa(fontes, repo, desde, execucoes):
    tarefas, das_prs = {}, {}
    for artefato in artefatos_das_execucoes(fontes.ler, repo, desde, execucoes):
        metricas = ler_metricas(repo, artefato, fontes.baixar)
        tarefas.setdefault(tarefa_de(fontes.ler, repo, metricas, das_prs), []).append(metricas)
    linhas = [somar_tarefa(tarefa, leituras) for tarefa, leituras in tarefas.items()]
    return sorted(linhas, key=lambda um: (-(um["tabela_microusd"] or 0), um["tarefa"]))


def preco(microusd):
    return "sem dado" if microusd is None else f"{microusd / 1_000_000:.2f}".replace(".", ",")


def contado(valor):
    return "sem dado" if valor is None else str(valor)


def linha_da_tarefa(um):
    parcial = f" (parcial: {um['sem_leitura']} sem leitura completa)" if um["sem_leitura"] else ""
    return (
        f"  {um['tarefa']}: {um['execucoes']} execuções, US$ {preco(um['tabela_microusd'])}, "
        f"entrada {contado(um['entrada'])}, cache escrito {contado(um['cache_escrito'])}, "
        f"cache lido {contado(um['cache_lido'])}, saída {contado(um['saida'])}{parcial}"
    )


def leitura_da_cota(leitura):
    if not leitura:
        return "ainda sem leitura"
    janelas = [
        f"{nome} {um['usado']}% (reinicia {um['reset']})" for nome, um in (leitura.get("janelas") or {}).items() if um
    ]
    return f"{leitura['at']}: {', '.join(janelas) or 'sem janela lida'}"


def linhas_do_texto(tarefas, mapas):
    linhas = ["Por tarefa (preço de tabela, não é o cobrado):", *map(linha_da_tarefa, tarefas)]
    if not tarefas:
        linhas.append("  sem contadores no período")
    linhas.append("Cota por mapa (anotada pelo Vigia desta máquina):")
    for chave, um in mapas.items():
        antes, depois = leitura_da_cota(um.get("antes")), leitura_da_cota(um.get("depois"))
        linhas.append(f"  {chave}: antes {antes}; depois {depois}")
    if not mapas:
        linhas.append("  sem registro no período")
    return linhas
