import argparse
import json
from collections import defaultdict
from pathlib import Path
from statistics import median

from scripts.fabrica import medicao

REPO = "itsfromvinicius/home-repo"
MEDIDAS = ("total_s", "espera_max_s", "maior_job_s", "agregacao_s", "tentativas", "minutos_maquina")


def chave(run):
    prs = run["pull_requests"]
    pr = prs[0]["number"] if run["event"] == "pull_request" and len(prs) == 1 else None
    return run["event"], pr, run["head_sha"]


def vincular(run, ler, numeros):
    if run["event"] != "pull_request" or run["pull_requests"]:
        return run
    sha = run["head_sha"]
    if sha not in numeros:
        prs = ler(f"repos/{REPO}/commits/{sha}/pulls?per_page=2")
        numeros[sha] = prs[0]["number"] if len(prs) == 1 else None
    return {**run, "pull_requests": [{"number": numeros[sha]}] if numeros[sha] else []}


def lista_completa(ler, url, chave_lista):
    por_id = {}
    total = None
    for pagina, itens in medicao.paginas(ler, url, chave_lista):
        anunciado = pagina.get("total_count")
        if type(anunciado) is not int or (total is not None and total != anunciado):
            raise ValueError("contagem ausente ou instável")
        total = anunciado
        if chave_lista == "workflow_runs" and total >= medicao.TETO_DA_BUSCA:
            raise ValueError("histórico truncado")
        for item in itens:
            numero = item.get("id")
            if type(numero) is not int or numero in por_id:
                raise ValueError("ID ausente ou repetido")
            por_id[numero] = item
    if len(por_id) != total:
        raise ValueError("lista incompleta")
    return por_id


def coletar(ids, ler=medicao.ler_do_github):
    raiz = f"repos/{REPO}/actions"
    selecionadas = {}
    numeros = {}
    for numero in sorted(set(ids)):
        run = ler(f"{raiz}/runs/{numero}")
        if run["id"] != numero or run["path"] != ".github/workflows/freios.yml":
            raise ValueError(f"{numero} não é uma execução dos Freios")
        selecionadas[numero] = vincular(run, ler, numeros)
    versoes = {chave(r) for r in selecionadas.values()}
    for sha in sorted({v[2] for v in versoes}):
        url = f"{raiz}/workflows/freios.yml/runs?head_sha={sha}&per_page=100"
        runs = lista_completa(ler, url, "workflow_runs")
        if any(r["id"] not in runs for r in selecionadas.values() if r["head_sha"] == sha):
            raise ValueError("execução solicitada ausente no histórico")
        vinculadas = (vincular(r, ler, numeros) for r in runs.values())
        selecionadas.update((r["id"], r) for r in vinculadas if chave(r) in versoes)
    for run in selecionadas.values():
        caminho = f"{raiz}/runs/{run['id']}"
        anteriores = [ler(f"{caminho}/attempts/{i}") for i in range(1, run["run_attempt"])]
        jobs = lista_completa(ler, f"{caminho}/jobs?filter=all&per_page=100", "jobs")
        yield {**run, "anteriores": anteriores}, medicao.trabalhos_sem_copias(jobs.values(), run)


def duracao(job):
    return medicao.segundos(job["started_at"], job["completed_at"])


def espera(job):
    fim = job["started_at"] if medicao.usou_maquina(job) else job["completed_at"]
    return medicao.segundos(job["created_at"], fim)


def tempos_validos(job):
    if not job["completed_at"] or not job["conclusion"]:
        return False
    if not medicao.usou_maquina(job):
        return job["conclusion"] in ("skipped", "cancelled")
    return job["started_at"] and job["created_at"] <= job["started_at"] <= job["completed_at"]


def completo(run, jobs):
    finais = {j["run_attempt"]: j["conclusion"] for j in jobs if j["name"] == "Freios"}
    if set(finais) != set(range(1, run["run_attempt"] + 1)):
        return False
    if run["conclusion"] == "success" and finais[run["run_attempt"]] != "success":
        return False
    return run["created_at"] <= run["updated_at"] and all(
        tempos_validos(j) and j["completed_at"] <= run["updated_at"] for j in jobs
    )


def prazo(total):
    if total is None:
        return None
    if total <= 120:
        return "alvo"
    return "no teto" if total <= 300 else "excedido"


def navegador(jobs):
    nome = "Testes do X no navegador"
    proprios = [j for j in jobs if j["name"].startswith(nome)]
    if proprios and all(j["conclusion"] == "skipped" for j in proprios):
        return "dispensado"
    passos = [p["conclusion"] for j in jobs for p in j.get("steps", []) if p["name"].startswith(nome)]
    if passos and set(passos) == {"success"}:
        return "executado"
    if passos and set(passos) == {"skipped"}:
        return "dispensado"
    return None


def cancelamentos(tentativas):
    intervalos = []
    for t in tentativas:
        if t["conclusion"] == "cancelled":
            inicio = t.get("created_at") if t.get("run_attempt") == 1 else t.get("run_started_at")
            intervalos.append([inicio, t.get("updated_at")])
    return intervalos


def medir(identidade, grupo):
    evento, pr, sha = identidade
    grupo.sort(key=lambda par: (par[0]["created_at"], par[0]["id"]))
    inicio = grupo[0][0]["created_at"]
    final = max((r for r, _ in grupo), key=lambda r: (r["updated_at"], r["id"]))
    jobs = [j for _, parte in grupo for j in parte]
    observados = [j for j in jobs if tempos_validos(j) and j["conclusion"] != "skipped"]
    usados = [j for j in observados if medicao.usou_maquina(j)]
    tentativas = [t for r, _ in grupo for t in [*r.get("anteriores", []), r]]
    historico = [t["conclusion"] for t in tentativas]
    lacuna = not all(completo(r, parte) for r, parte in grupo) or (evento == "pull_request" and not pr)
    categoria = "incompleta" if lacuna or not all(historico) else final["conclusion"]
    total = medicao.segundos(inicio, final["updated_at"]) if all(r["conclusion"] for r, _ in grupo) else None
    return {
        "evento": evento,
        "pr": pr,
        "sha": sha,
        "inicio": inicio,
        "fim": final["updated_at"] if total is not None else None,
        "navegador": navegador(jobs),
        "runs": [r["id"] for r, _ in grupo],
        "resultados": historico,
        "cancelamentos": cancelamentos(tentativas),
        "categoria": categoria,
        "prazo": prazo(total),
        "atingiu": categoria == "success" and prazo(total) == "alvo",
        "total_s": total,
        "tentativas": len(historico),
        "espera_max_s": max(map(espera, observados), default=None),
        "maior_job_s": max(map(duracao, usados), default=None),
        "minutos_maquina": round(sum(map(duracao, usados)) / 60, 4),
        "agregacao_s": sum(duracao(j) for j in usados if j["name"] == "Freios"),
        "jobs_cancelados": sum(j["conclusion"] == "cancelled" for j in jobs),
        "jobs_falhos": sum(j["conclusion"] == "failure" for j in jobs),
    }


def estatisticas(valores):
    return [median(valores), medicao.percentil(valores, 90), max(valores)] if valores else None


def substitutas(linha, linhas):
    return [
        x["sha"]
        for x in linhas
        if linha["pr"]
        and x["pr"] == linha["pr"]
        and x["sha"] != linha["sha"]
        and any(a and b and a < x["inicio"] <= b for a, b in linha["cancelamentos"])
    ]


def validar_cargas(cargas):
    if not isinstance(cargas, dict):
        raise ValueError("esperado um mapa de cargas")
    for par in cargas.values():
        if not isinstance(par, list) or len(par) != 2 or any(type(n) is not int or n < 0 for n in par):
            raise ValueError("carga exige dois inteiros não negativos")
    return cargas


def resumo(categorias):
    return {
        cat: {k: estatisticas([l[k] for l in itens if l[k] is not None]) for k in MEDIDAS}
        for cat, itens in categorias.items()
    }


def relatorio(amostra, cargas=None):
    cargas = validar_cargas({} if cargas is None else cargas)
    grupos = defaultdict(list)
    for run, jobs in amostra:
        grupos[chave(run)].append((run, jobs))
    linhas = [medir(k, grupo) for k, grupo in grupos.items()]
    categorias = defaultdict(lambda: defaultdict(list))
    prs = {}
    for linha in linhas:
        linha["possivel_substituicao"] = substitutas(linha, linhas)
        linha["carga"] = cargas.get(str(linha["runs"][0]))
        categorias[linha["evento"]][linha["categoria"]].append(linha)
        if pr := linha["pr"]:
            prs[pr] = prs.get(pr, True) and linha["atingiu"]
    return {
        "versoes": linhas,
        "prs": prs,
        "ordem": ["mediana", "p90", "maximo"],
        "fim_por": "updated_at",
        "resumo": resumo(categorias["pull_request"]),
        "resumo_push": resumo(categorias["push"]),
    }


def comparaveis(linhas):
    return [x for x in linhas if x["pr"] and x["categoria"] == "success" and x["carga"] and x["navegador"]]


def distancia(a, b):
    rodando, esperando = (abs(x - y) for x, y in zip(a["carga"], b["carga"], strict=True))
    total = abs(sum(a["carga"]) - sum(b["carga"]))
    if a["navegador"] == b["navegador"] and rodando <= 3 and esperando <= 5 and total <= 5:
        return rodando + esperando, total, a["inicio"]
    return None


def comparar(antes, depois):
    pares = []
    historico = comparaveis(antes)
    ids = {i for x in antes for i in x["runs"]}
    for nova in comparaveis(depois):
        if ids.intersection(nova["runs"]):
            continue
        opcoes = [(d, x) for x in historico if (d := distancia(x, nova))]
        if opcoes:
            antiga = min(opcoes, key=lambda par: par[0])[1]
            pares.append((antiga, nova))
    saida = {"resultado": "inconclusivo", "pares": [[a["runs"][0], b["runs"][0]] for a, b in pares]}
    if len({a["runs"][0] for a, _ in pares}) >= 3:
        anterior, atual = [median(x["total_s"] for x in lado) for lado in zip(*pares)]
        saida["medianas_s"] = [anterior, atual]
        saida["resultado"] = "ganhou" if atual < anterior else "piorou" if atual > anterior else "empatou"
    return saida


def main():
    parser = argparse.ArgumentParser(description="Relatório por versão a partir dos IDs das execuções dos Freios.")
    parser.add_argument("ids", nargs="+", type=int)
    parser.add_argument("--antes", nargs="+", type=int)
    parser.add_argument("--cargas", type=Path)
    args = parser.parse_args()
    cargas = validar_cargas(json.loads(args.cargas.read_text(encoding="utf-8"))) if args.cargas else {}
    dados = relatorio(coletar(args.ids), cargas)
    if args.antes:
        dados["antes"] = relatorio(coletar(args.antes), cargas)
        dados["comparacao"] = comparar(dados["antes"]["versoes"], dados["versoes"])
    print(json.dumps(dados, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
