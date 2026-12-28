import argparse
import datetime as dt
import json
import sys

from scripts.fabrica import ciclo_entrada, ciclo_fatos, ciclo_texto, medicao
from scripts.freios import saida_utf8
from scripts.freios.instalar import Falha


def minutos(inicio, fim):
    return (fim - inicio).total_seconds() / 60


def resumo(valores, censurados=0, sem_dado=0):
    return {
        "medidos": len(valores),
        "p50_min": medicao.percentil(valores, 50),
        "p90_min": medicao.percentil(valores, 90),
        "censurados": censurados,
        "sem_dado": sem_dado,
    }


def entrega(issue, prs):
    pr = prs.get(issue["declarada"])
    if not pr or pr["estado"] != "mesclada":
        return None
    if issue["reaberta"] and issue["reaberta"] >= pr["mescla"]["quando"]:
        return None
    return pr


def primeira_pr(issue, prs):
    return min((prs[n]["abertura"] for n in issue["prs"] if prs[n]["abertura"]), default=None)


def issue_ate_pr(issues, prs):
    valores, censurados, sem_dado = [], 0, 0
    for issue in issues.values():
        primeira = primeira_pr(issue, prs)
        if not issue["prs"]:
            censurados += not issue["fechada"]
        elif issue["abertura"] and primeira and primeira >= issue["abertura"]:
            valores.append(minutos(issue["abertura"], primeira))
        else:
            sem_dado += 1
    return resumo(valores, censurados, sem_dado)


def pr_ate_merge(prs):
    mescladas = [pr for pr in prs.values() if pr["estado"] == "mesclada"]
    valores = [minutos(pr["abertura"], pr["mescla"]["quando"]) for pr in mescladas if pr["abertura"]]
    abertas = sum(1 for pr in prs.values() if pr["estado"] == "aberta")
    return resumo(valores, abertas, len(mescladas) - len(valores))


def issue_ate_merge(issues, prs):
    valores, censurados, sem_dado = [], 0, 0
    for issue in issues.values():
        entregue = entrega(issue, prs)
        if not entregue:
            censurados += not issue["fechada"]
        elif issue["abertura"]:
            valores.append(minutos(issue["abertura"], entregue["mescla"]["quando"]))
        else:
            sem_dado += 1
    return resumo(valores, censurados, sem_dado)


def duracoes(etapas):
    saida = {}
    for nome in ciclo_entrada.ETAPAS:
        dela = [um for um in etapas if um["nome"] == nome]
        valores = [minutos(um["inicio"], um["quando"]) for um in dela if "inicio" in um]
        saida[nome] = resumo(valores, sem_dado=len(dela) - len(valores))
        saida[nome]["falhas"] = sum(1 for um in dela if um["resultado"] == "falha")
    return saida


def esperas(etapas):
    por_pr, pares = {}, {}
    for um in etapas:
        if "pr" in um and "inicio" in um:
            por_pr.setdefault(um["pr"], []).append(um)
    for dela in por_pr.values():
        dela.sort(key=lambda um: um["inicio"])
        for antes, depois in zip(dela, dela[1:]):
            if depois["inicio"] >= antes["quando"]:
                par = f"{antes['nome']}→{depois['nome']}"
                pares.setdefault(par, []).append(minutos(antes["quando"], depois["inicio"]))
    return {par: resumo(valores) for par, valores in sorted(pares.items())}


def correcoes(pr):
    corrigidas = set()
    for sinal in pr["sinais"]:
        if "sha" not in sinal:
            continue
        depois = (um for um in pr["commits"] if um["quando"] > sinal["quando"] and um["sha"] != sinal["sha"])
        correcao = next(depois, None)
        if correcao:
            corrigidas.add(correcao["sha"])
    return len(corrigidas)


def devolucao(prs):
    encerradas = [pr for pr in prs.values() if pr["estado"] != "aberta"]
    abertas = [pr for pr in prs.values() if pr["estado"] == "aberta"]
    devolvidas = sum(1 for pr in encerradas if correcoes(pr))
    return {
        "universo": len(prs),
        "encerradas": len(encerradas),
        "devolvidas": devolvidas,
        "taxa": devolvidas / len(encerradas) if encerradas else None,
        "abertas_censuradas": len(abertas),
        "abertas_ja_devolvidas": sum(1 for pr in abertas if correcoes(pr)),
        "devolucoes": sum(map(correcoes, prs.values())),
    }


def sem_avanco(issues, prs, corte, prazo_h):
    def parado(item):
        return corte - (item["avanco"] or item["mencao"]) > dt.timedelta(hours=prazo_h)

    return {
        "prazo_h": prazo_h,
        "issues": sorted(n for n, um in issues.items() if not um["fechada"] and not entrega(um, prs) and parado(um)),
        "prs": sorted(n for n, um in prs.items() if um["estado"] == "aberta" and parado(um)),
    }


def voltas(issues, prs, fontes):
    achadas = {
        "reabertura": sum(1 for um in (*issues.values(), *prs.values()) if um["reaberta"]),
        "reversao": sum(1 for um in prs.values() if um["revertida"]),
    }
    return {nome: {"vistas": total, "completa": nome in fontes} for nome, total in achadas.items()}


def intencao(issue, prs):
    entregue = entrega(issue, prs)
    if not entregue:
        return ("encerrada sem entrega" if issue["fechada"] else "não entregue"), None
    pendente = "pendente pós-entrada"
    inicio = primeira_pr(issue, prs)
    if not issue["criterios"] or not inicio or issue["criterios"][0]["quando"] > inicio:
        return pendente, "sem critério inicial"
    reversoes = (prs[n]["revertida"] for n in issue["prs"])
    if any(um and um >= entregue["mescla"]["quando"] for um in reversoes):
        return pendente, "entrega revertida"
    versao, sha = issue["criterios"][-1]["versao"], entregue["mescla"]["sha"]
    da_versao = [um for um in issue["provas"] if um["versao"] == versao]
    validas = [um for um in da_versao if um["sha"] == sha]
    if validas:
        return ("verificada" if validas[-1]["resultado"] == "passou" else "reprovada"), None
    if da_versao:
        return pendente, "prova de outro SHA"
    return pendente, "requisito alterado" if issue["provas"] else "sem prova"


def lacunas(fatos, fontes, intencoes):
    issues, prs, etapas = fatos["issues"], fatos["prs"], fatos["etapas"]
    motivos = [motivo for _, motivo in intencoes.values()]
    sem_prova = sum(motivos.count(um) for um in ("sem prova", "prova de outro SHA", "requisito alterado"))
    sem_declaracao = sum(
        1
        for um in prs.values()
        if um["estado"] == "mesclada" and um["issues"] and all(issues[n]["declarada"] is None for n in um["issues"])
    )
    sem_sha = sum(1 for um in prs.values() for sinal in um["sinais"] if "sha" not in sinal)
    contadas = [
        ("sem critério inicial", "intenção verificada", motivos.count("sem critério inicial")),
        ("sem prova da versão entregue", "intenção verificada", sem_prova),
        ("PR mesclada sem entrega integral declarada", "issue→merge", sem_declaracao),
        ("issue sem abertura", "issue→PR e issue→merge", sum(1 for um in issues.values() if not um["abertura"])),
        ("PR sem abertura", "PR→merge", sum(1 for um in prs.values() if not um["abertura"])),
        ("PR sem vínculo com issue", "issue→PR e issue→merge", sum(1 for um in prs.values() if not um["issues"])),
        ("etapa sem PR", "esperas e devolução", sum(1 for um in etapas if "pr" not in um)),
        ("etapa sem início", "duração e esperas", sum(1 for um in etapas if "inicio" not in um)),
        ("falha ou pedido sem SHA", "devolução", sem_sha),
    ]
    contadas += [
        (f"{nome} sem fonte completa", nome, len(issues) + len(prs))
        for nome in ciclo_entrada.FONTES
        if nome not in fontes
    ]
    achadas = [{"lacuna": nome, "afeta": afeta, "casos": casos} for nome, afeta, casos in contadas if casos]
    return sorted(achadas, key=lambda um: (-um["casos"], um["lacuna"]))


def medir(entrada):
    fatos = ciclo_fatos.montar(entrada["eventos"])
    issues, prs, etapas = fatos["issues"], fatos["prs"], fatos["etapas"]
    intencoes = {numero: intencao(issue, prs) for numero, issue in sorted(issues.items())}
    return {
        "observado_ate": entrada["corte"].strftime(medicao.FORMATO),
        "universo": {
            "issues": len(issues),
            "prs": len(prs),
            "execucoes": len({(um["execucao"], um["tentativa"]) for um in etapas}),
            "eventos": fatos["eventos"],
            "repetidos": fatos["repetidos"],
            "depois_do_corte": entrada["depois_do_corte"],
        },
        "tempos": {
            "issue→PR": issue_ate_pr(issues, prs),
            "PR→merge": pr_ate_merge(prs),
            "issue→merge": issue_ate_merge(issues, prs),
        },
        "etapas": duracoes(etapas),
        "esperas": esperas(etapas),
        "devolucao": devolucao(prs),
        "sem_avanco": sem_avanco(issues, prs, entrada["corte"], entrada["prazo_h"]),
        "voltas": voltas(issues, prs, entrada["fontes"]),
        "intencao": [{"issue": n, "estado": estado, "motivo": motivo} for n, (estado, motivo) in intencoes.items()],
        "lacunas": lacunas(fatos, entrada["fontes"], intencoes),
    }


def main(argv=None):
    saida_utf8.configurar()
    analisador = argparse.ArgumentParser(
        prog="python -m scripts.fabrica.ciclo",
        description="Ciclo issue → PR → merge → intenção, de um arquivo local de eventos; só lê.",
    )
    analisador.add_argument("--entrada", required=True, help="JSON descrito em docs/fabrica.md")
    analisador.add_argument("--json", action="store_true")
    opcoes = analisador.parse_args(argv)
    try:
        medida = medir(ciclo_entrada.ler(opcoes.entrada))
    except Falha as erro:
        print(erro, file=sys.stderr)
        return 1
    print(json.dumps(medida, ensure_ascii=False, indent=2) if opcoes.json else ciclo_texto.texto(medida))
    return 0


if __name__ == "__main__":
    sys.exit(main())
