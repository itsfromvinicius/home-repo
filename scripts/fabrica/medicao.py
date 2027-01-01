import datetime as dt
import json
import math
from collections.abc import Callable
from typing import NamedTuple
from urllib.parse import quote

from scripts.fabrica import custo_por_tarefa, fluxo_das_etapas
from scripts.freios.instalar import Falha, rodar

FORMATO = "%Y-%m-%dT%H:%M:%SZ"
PAGINA = 100
TETO_DA_BUSCA = 1000


def ler_do_github(caminho):
    return json.loads(rodar(["gh", "api", caminho]))


def instante(texto):
    lido = dt.datetime.fromisoformat(texto.replace("Z", "+00:00"))
    return lido.astimezone(dt.timezone.utc) if lido.tzinfo else lido.replace(tzinfo=dt.timezone.utc)


def segundos(inicio, fim):
    return max(0.0, (instante(fim) - instante(inicio)).total_seconds())


def percentil(valores, qual):
    ordenados = sorted(valores)
    return ordenados[math.ceil(qual * len(ordenados) / 100) - 1] if ordenados else None


def paginas(ler, caminho, chave):
    pagina = 1
    while True:
        lido = ler(f"{caminho}&page={pagina}")
        itens = lido[chave] if chave else lido
        yield lido, itens
        if len(itens) < PAGINA:
            return
        pagina += 1


def execucoes_do_periodo(ler, repo, desde, ate):
    filtro = f"created={desde.strftime(FORMATO)}..{ate.strftime(FORMATO)}"
    achadas = {}
    for lido, itens in paginas(ler, f"repos/{repo}/actions/runs?{filtro}&per_page={PAGINA}", "workflow_runs"):
        if lido["total_count"] >= TETO_DA_BUSCA:
            return execucoes_das_metades(ler, repo, desde, ate)
        achadas.update((um["id"], um) for um in itens)
    return list(achadas.values())


def execucoes_das_metades(ler, repo, desde, ate):
    um = dt.timedelta(seconds=1)
    if ate - desde < um:
        raise Falha(f"execuções demais em {desde.strftime(FORMATO)}: o GitHub corta a lista")
    meio = desde + dt.timedelta(seconds=int((ate - desde).total_seconds()) // 2)
    return execucoes_do_periodo(ler, repo, desde, meio) + execucoes_do_periodo(ler, repo, meio + um, ate)


def trabalhos_da_execucao(ler, repo, execucao):
    caminho = f"repos/{repo}/actions/runs/{execucao['id']}/jobs?filter=all&per_page={PAGINA}"
    itens = [um for _, pagina in paginas(ler, caminho, "jobs") for um in pagina]
    return trabalhos_sem_copias(itens, execucao)


def trabalhos_sem_copias(itens, execucao):
    vistos = {}
    etapa = fluxo_das_etapas.etapa_da(execucao)
    for item in sorted(itens, key=lambda um: um.get("run_attempt") or 1):
        chave = (item["name"], item.get("started_at"), item.get("completed_at"))
        passo = f"{etapa or item.get('workflow_name') or execucao['name']} / {item['name']}"
        vistos.setdefault(chave, {**item, "passo": passo})
    return list(vistos.values())


def usou_maquina(trabalho):
    return trabalho.get("conclusion") != "skipped" and bool(trabalho.get("runner_id"))


def somar(trabalhos):
    esperas = [segundos(um["created_at"], um["started_at"]) for um in trabalhos]
    duracoes = [segundos(um["started_at"], um["completed_at"]) for um in trabalhos if um.get("completed_at")]
    return {
        "trabalhos": len(trabalhos),
        "minutos": sum(duracoes) / 60,
        "espera_p50_s": percentil(esperas, 50),
        "espera_p90_s": percentil(esperas, 90),
    }


def maquinas(ler, repo, execucoes):
    todos = [item for um in execucoes for item in trabalhos_da_execucao(ler, repo, um)]
    usados = [um for um in todos if usou_maquina(um)]
    passos = {}
    for um in usados:
        passos.setdefault(um["passo"], []).append(um)
    return {
        **somar(usados),
        "sem_terminar": sum(1 for um in todos if um.get("status") != "completed"),
        "passos": {nome: somar(itens) for nome, itens in passos.items()},
    }


def mescladas(ler, repo, desde, ate):
    principal = ler(f"repos/{repo}")["default_branch"]
    caminho = f"repos/{repo}/pulls?state=closed&base={quote(principal)}&sort=updated&direction=desc&per_page={PAGINA}"
    achadas = {}
    for _, itens in paginas(ler, caminho, None):
        for pr in itens:
            if pr.get("merged_at") and desde <= instante(pr["merged_at"]) <= ate:
                achadas[pr["number"]] = pr
        if itens and instante(itens[-1]["updated_at"]) < desde:
            break
    return list(achadas.values())


def pushes_da_pr(ler, repo, pr):
    origem = (pr["head"].get("repo") or {}).get("full_name")
    ramo = quote(pr["head"]["ref"], safe="")
    caminho = f"repos/{repo}/actions/runs?branch={ramo}&event=pull_request&per_page={PAGINA}"
    abertura, entrada = instante(pr["created_at"]), instante(pr["merged_at"])
    heads = set()
    for _, itens in paginas(ler, caminho, "workflow_runs"):
        for um in itens:
            daqui = (um.get("head_repository") or {}).get("full_name") == origem
            if origem and daqui and abertura <= instante(um["created_at"]) <= entrada:
                heads.add(um["head_sha"])
    return len(heads)


def ate_entrar(ler, repo, pr):
    commit = ler(f"repos/{repo}/commits/{pr['head']['sha']}")
    return segundos(commit["commit"]["committer"]["date"], pr["merged_at"]) / 60


def entregas(ler, repo, desde, ate):
    prs = mescladas(ler, repo, desde, ate)
    pushes = [total for total in (pushes_da_pr(ler, repo, pr) for pr in prs) if total]
    tempos = [ate_entrar(ler, repo, pr) for pr in prs]
    return {
        "mescladas": len(prs),
        "pushes_medidos": len(pushes),
        "pushes_p50": percentil(pushes, 50),
        "pushes_p90": percentil(pushes, 90),
        "pushes_media": sum(pushes) / len(pushes) if pushes else None,
        "ate_entrar_p50_min": percentil(tempos, 50),
        "ate_entrar_p90_min": percentil(tempos, 90),
    }


def cota_dos_mapas(desde, ate):
    from scripts import crew

    return crew.module("crew_cota_mapas").no_periodo(desde, ate)


class Fontes(NamedTuple):
    ler: Callable = ler_do_github
    baixar: Callable = custo_por_tarefa.baixar_do_github
    mapas: Callable = cota_dos_mapas


DO_GITHUB = Fontes()


def medir(repo, desde, ate, fontes=DO_GITHUB):
    ler = fontes.ler
    if ate <= desde:
        raise Falha("o fim do período precisa vir depois do começo")
    medida = {"repo": repo, "desde": desde.strftime(FORMATO), "ate": ate.strftime(FORMATO)}
    medida.update(entregas(ler, repo, desde, ate))
    execucoes = [um for um in execucoes_do_periodo(ler, repo, desde, ate) if um.get("conclusion") != "skipped"]
    medida.update(maquinas(ler, repo, execucoes))
    medida["tarefas"] = custo_por_tarefa.por_tarefa(fontes, repo, medida["desde"], execucoes)
    medida["mapas"] = fontes.mapas(desde, ate)
    total = medida["mescladas"]
    medida["trabalhos_por_pr"] = medida["trabalhos"] / total if total else None
    medida["minutos_por_pr"] = medida["minutos"] / total if total else None
    return medida


def numero(valor):
    return "sem dado" if valor is None else f"{valor:.1f}".removesuffix(".0").replace(".", ",")


def linha_do_passo(nome, um):
    return (
        f"  {nome}: {um['trabalhos']} trabalhos, {numero(um['minutos'])} min, "
        f"espera p50 {numero(um['espera_p50_s'])} s, p90 {numero(um['espera_p90_s'])} s"
    )


def texto(medida):
    linhas = [
        f"{medida['repo']} de {medida['desde']} a {medida['ate']}",
        f"PRs mescladas: {medida['mescladas']}",
        f"Por PR mesclada: {numero(medida['trabalhos_por_pr'])} trabalhos, {numero(medida['minutos_por_pr'])} min de máquina",
        f"Espera por máquina: p50 {numero(medida['espera_p50_s'])} s, p90 {numero(medida['espera_p90_s'])} s",
        f"Pushes por PR: p50 {numero(medida['pushes_p50'])}, p90 {numero(medida['pushes_p90'])}, "
        f"média {numero(medida['pushes_media'])} ({medida['pushes_medidos']} de {medida['mescladas']} PRs)",
        f"Último commit até entrar: p50 {numero(medida['ate_entrar_p50_min'])} min, "
        f"p90 {numero(medida['ate_entrar_p90_min'])} min",
        f"Total: {medida['trabalhos']} trabalhos, {numero(medida['minutos'])} min",
    ]
    if medida["sem_terminar"]:
        linhas.append(f"Atenção: {medida['sem_terminar']} trabalhos ainda sem terminar; meça de novo depois.")
    passos = sorted(medida["passos"].items(), key=lambda item: (-item[1]["minutos"], item[0]))
    linhas += ["Por passo:"] + [linha_do_passo(nome, um) for nome, um in passos]
    return "\n".join(linhas + custo_por_tarefa.linhas_do_texto(medida["tarefas"], medida["mapas"]))
