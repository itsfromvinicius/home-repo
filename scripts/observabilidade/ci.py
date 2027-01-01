import argparse
import datetime as dt
import json
import statistics
from collections import Counter
from pathlib import Path

USO = """Resume o tempo do CI por job e passo, sem consultar o GitHub. Guarde cada rodada do mesmo workflow com:
gh run view <id> --json jobs,conclusion,createdAt,startedAt,attempt > rodada.json"""


def ler(caminhos):
    rodadas = []
    for caminho in caminhos:
        try:
            rodada = json.loads(Path(caminho).read_text(encoding="utf-8-sig"))
            if not isinstance(rodada["jobs"], list):
                raise TypeError
        except (OSError, ValueError, KeyError, TypeError) as erro:
            raise ValueError(f"{caminho}: não é o JSON de `gh run view --json jobs`") from erro
        rodadas.append(rodada)
    return rodadas


def instante(texto):
    if not texto or texto.startswith("0001-"):
        return None
    return dt.datetime.fromisoformat(texto.replace("Z", "+00:00"))


def segundos(inicio, fim):
    inicio, fim = instante(inicio), instante(fim)
    if inicio is None or fim is None or fim < inicio:
        return None
    return int((fim - inicio).total_seconds())


def cancelada(rodada):
    if "conclusion" in rodada:
        return rodada["conclusion"] == "cancelled"
    return any(job.get("conclusion") == "cancelled" for job in rodada["jobs"])


def pedido(rodada):
    if rodada.get("startedAt"):
        return rodada["startedAt"]
    return rodada.get("createdAt") if rodada.get("attempt", 1) == 1 else None


def nomeados(passos):
    vistos = Counter()
    for passo in passos:
        nome = passo["name"]
        vistos[nome] += 1
        yield nome if vistos[nome] == 1 else f"{nome} ({vistos[nome]})", passo


def novo():
    return dict(duracao=[], pulados=0, cancelados=0)


def anotar(registro, item):
    if item.get("conclusion") == "skipped":
        registro["pulados"] += 1
    elif item.get("conclusion") == "cancelled":
        registro["cancelados"] += 1
    else:
        registro["duracao"].append(segundos(item.get("startedAt"), item.get("completedAt")))
        return True
    return False


def juntar(jobs, rodada):
    for job in rodada["jobs"]:
        registro = jobs.setdefault(job["name"], dict(novo(), espera=[], passos={}))
        if anotar(registro, job):
            registro["espera"].append(segundos(pedido(rodada), job.get("startedAt")))
        for nome, passo in nomeados(job.get("steps") or []):
            anotar(registro["passos"].setdefault(nome, novo()), passo)


def mais_longos(rodada):
    duracoes = {
        job["name"]: segundos(job.get("startedAt"), job.get("completedAt"))
        for job in rodada["jobs"]
        if job.get("conclusion") != "skipped"
    }
    if not duracoes or None in duracoes.values():
        return []
    return [nome for nome, duracao in duracoes.items() if duracao == max(duracoes.values())]


def medidas(valores):
    presentes = [v for v in valores if v is not None]
    return dict(
        n=len(presentes),
        ausentes=len(valores) - len(presentes),
        mediana=statistics.median(presentes) if presentes else None,
        pior=max(presentes, default=None),
    )


def fechar(registro):
    saida = dict(registro, duracao=medidas(registro["duracao"]))
    if "passos" in registro:
        saida["espera"] = medidas(registro["espera"])
        saida["passos"] = {nome: fechar(passo) for nome, passo in registro["passos"].items()}
    return saida


def resumir(rodadas):
    validas = [r for r in rodadas if not cancelada(r)]
    jobs, segura, sem_segura = {}, Counter(), 0
    for rodada in validas:
        juntar(jobs, rodada)
        longos = mais_longos(rodada)
        segura.update(longos)
        sem_segura += not longos
    return dict(
        rodadas=len(validas),
        canceladas=len(rodadas) - len(validas),
        jobs={nome: fechar(job) for nome, job in jobs.items()},
        segura=dict(segura.most_common()),
        sem_segura=sem_segura,
    )


def tempo(valor):
    if valor is None:
        return "ausente"
    minutos, resto = divmod(valor, 60)
    return f"{int(minutos)}m{resto:02g}s" if minutos else f"{resto:g}s"


def linha(nome, registro):
    duracao, espera = registro["duracao"], registro.get("espera")
    contagens = [f"{duracao['n']} medidas"]
    extras = dict(ausentes=duracao["ausentes"], pulados=registro["pulados"], cancelados=registro["cancelados"])
    contagens += [f"{quantos} {rotulo}" for rotulo, quantos in extras.items() if quantos]
    colunas = [nome.replace("|", "\\|"), tempo(duracao["mediana"]), tempo(duracao["pior"])]
    colunas += [tempo(espera["mediana"]), tempo(espera["pior"])] if espera else ["-", "-"]
    return f"| {' | '.join(colunas + [', '.join(contagens)])} |"


def relatorio(resumo):
    total = resumo["rodadas"]
    texto = [f"Rodadas medidas: {total}. Canceladas, fora das contas: {resumo['canceladas']}.", ""]
    texto.append("Job que segura o total (o mais longo de cada rodada):")
    texto += [f"- {nome}: o mais longo em {vezes} de {total}" for nome, vezes in resumo["segura"].items()]
    if resumo["sem_segura"] or not total:
        texto.append(f"- ausente em {resumo['sem_segura']} de {total}: falta horário de algum job ou nenhum rodou")
    texto += ["", "A espera conta do início da rodada até o job começar, incluindo os jobs de que ele depende.", ""]
    texto.append("| Job / passo | Mediana | Pior | Espera mediana | Pior espera | Amostras |")
    texto.append("|---|---|---|---|---|---|")
    for nome, job in resumo["jobs"].items():
        texto.append(linha(nome, job))
        texto += [linha(f"↳ {passo}", registro) for passo, registro in job["passos"].items()]
    return "\n".join(texto)


def main(argv=None):
    parser = argparse.ArgumentParser(description=USO, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("rodadas", nargs="+", type=Path, help="um arquivo JSON por rodada")
    try:
        print(relatorio(resumir(ler(parser.parse_args(argv).rodadas))))
    except (ValueError, KeyError, TypeError, AttributeError) as erro:
        parser.exit(1, f"Não gerei o relatório. {erro}\n")


if __name__ == "__main__":
    main()
