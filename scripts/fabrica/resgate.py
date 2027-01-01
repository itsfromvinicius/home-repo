from collections import Counter

from scripts.fabrica import historico_paradas as historico
from scripts.fabrica import medicao
from scripts.freios.instalar import Falha

BOT = "agent-factory[bot]"
ANTIGO = "A Fábrica parou aqui: "
AVISO = "<!-- fabrica:parada-da-pr -->"


def listar(ler, rota):
    paginas = medicao.paginas(ler, f"{rota}?per_page={medicao.PAGINA}", None)
    return [item for _, pagina in paginas for item in pagina]


def so_da_fabrica(ler, rota):
    commits = listar(ler, rota)
    if len(commits) >= 250:
        raise Falha(f"{rota}: o GitHub limita a lista a 250 commits")
    return all(c["commit"][campo]["name"] == BOT for c in commits for campo in ("author", "committer"))


def aviso(item):
    corpo = item.get("body") or ""
    if corpo.startswith(ANTIGO):
        dito = corpo.removeprefix(ANTIGO).partition("\n")[0]
        return dito.partition(" ([log]")[0].partition(". ")[0].rstrip(".")
    if corpo.startswith(AVISO):
        for linha in corpo.splitlines():
            if linha.startswith("- Motivo: "):
                return linha.removeprefix("- Motivo: ")
    return None


def motivo_antigo(hora, comentarios):
    for item in comentarios:
        if not historico.confiavel(item) or not item.get("created_at"):
            continue
        if item.get("updated_at", item["created_at"]) != item["created_at"]:
            continue
        atraso = (medicao.instante(item["created_at"]) - hora).total_seconds()
        if -5 <= atraso <= 60 and (motivo := aviso(item)):
            return motivo
    return "sem registro"


def grupo(motivo):
    if "teto de " in motivo:
        return "teto de rodadas"
    if "caminho reservado" in motivo or "a Porta pede" in motivo or "risco é ALTA" in motivo:
        return "caminho ou risco reservado à mescla manual"
    base, separador, _ = motivo.partition(" é manual: ")
    return base + separador.removesuffix(": ")


def episodios(numero, eventos, comentarios):
    paradas = []
    for evento, acao, registro in historico.associar(eventos, comentarios):
        if acao == "Parada":
            inicio = evento["created_at"]
            motivo = registro.motivo if registro else motivo_antigo(medicao.instante(inicio), comentarios)
            paradas.append(dict(pr=numero, inicio=inicio, motivo=grupo(motivo), quem="desconhecido"))
        else:
            paradas[-1]["liberacao"] = f"{evento['label']['name']} retirada em {evento['created_at']}"
            paradas[-1]["quem"] = registro.papel if registro else historico.papel(evento, eventos)
    return paradas


def da_pr(ler, repo, pr):
    numero = pr["number"]
    rota = f"repos/{repo}/issues/{numero}"
    fim = medicao.instante(pr["merged_at"])
    eventos = [e for e in listar(ler, f"{rota}/events") if medicao.instante(e["created_at"]) < fim]
    if not any(historico.transicoes(eventos)):
        return []
    return episodios(numero, eventos, listar(ler, f"{rota}/comments"))


def medir(repo, desde, ate, ler):
    if ate <= desde:
        raise Falha("o fim do período precisa vir depois do começo")
    dias, paradas, outras = {}, [], []
    prs = medicao.mescladas(ler, repo, desde, ate)
    for pr in sorted(prs, key=lambda p: (p["merged_at"], p["number"])):
        entrada = medicao.instante(pr["merged_at"])
        if entrada >= ate:
            continue
        ramo = pr["head"]["ref"]
        if ramo.startswith("pi/"):
            outras.extend(da_pr(ler, repo, pr))
            continue
        if not ramo.startswith("agent/issue"):
            continue
        dia = dias.setdefault(entrada.date().isoformat(), {"total": 0, "sem_resgate": []})
        dia["total"] += 1
        if pausas := da_pr(ler, repo, pr):
            paradas.extend(pausas)
        elif so_da_fabrica(ler, f"repos/{repo}/pulls/{pr['number']}/commits"):
            dia["sem_resgate"].append(pr["number"])
    return {"dias": dias, "paradas": paradas, "outras": outras}


def detalhe(p):
    linha = f"#{p['pr']} {p['inicio']}: {p['motivo']} | {p['quem']}"
    if "liberacao" in p:
        linha += f" | intervenção: {p['liberacao']}"
    return linha


def texto(medida):
    linhas = ["PRs da Fábrica por dia de mescla (UTC):" if medida["dias"] else "Nenhuma PR da Fábrica mesclada."]
    for data, dia in medida["dias"].items():
        numeros = ", ".join(f"#{n}" for n in dia["sem_resgate"])
        base = f"{data}: {len(dia['sem_resgate'])} de {dia['total']} sem resgate"
        linhas.append(f"{base} ({numeros})" if numeros else base)
    liberadas = [p for p in medida["paradas"] if "liberacao" in p]
    for campo, titulo, paradas in (
        ("motivo", "Motivos das paradas", medida["paradas"]),
        ("quem", "Quem destravou", liberadas),
    ):
        linhas.append(titulo + ":")
        contagem = Counter(p[campo] for p in paradas)
        linhas.extend(f"  {n} {nome}" for nome, n in contagem.most_common())
    linhas.extend(map(detalhe, medida["paradas"]))
    if medida["outras"]:
        linhas.append("Paradas em ramos pi/ (fora da taxa da Fábrica):")
        linhas.extend(map(detalhe, medida["outras"]))
    return "\n".join(linhas)
