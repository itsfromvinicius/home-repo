import argparse
import json
import sys

from scripts.fabrica import meta_entrada, meta_serie
from scripts.fabrica.medicao import numero
from scripts.fabrica.meta_passo import proximo_passo
from scripts.freios import saida_utf8
from scripts.freios.instalar import Falha


def piorou(meta, valor, base):
    folga = meta["tolerancia"]
    return valor > base + folga if meta["sentido"] == "teto" else valor < base - folga


def regressoes(entrada, numeros, itens, perdidos):
    meta, baseline = entrada["meta"], entrada["baseline"]
    pior = numeros["maximo" if meta["sentido"] == "teto" else "minimo"]
    achadas = ["erro obrigatório não detectado"] if perdidos else []
    for nome, valor, base in (("p50", numeros["p50"], baseline["p50"]), ("pior caso", pior, baseline["pior"])):
        if valor is not None and piorou(meta, valor, base):
            achadas.append(f"{nome} pior que o baseline além da tolerância")
    ja_atingiu = any(um["veredito"] == "atingida" for um in entrada["historico"])
    if ja_atingiu and any(not um["atingiu"] and not um["substituido"] for um in itens):
        achadas.append("recaída depois de atingir a meta")
    return achadas


def escolher_veredito(lacunas, achadas, itens):
    if lacunas:
        return "inconclusiva"
    if achadas:
        return "em regressão"
    if any(not um["atingiu"] and not um["substituido"] for um in itens):
        return "fora da meta"
    return "atingida"


def por_pr(entrada, itens, lacunas):
    estados = {}
    for pr in (um["pr"] for um in entrada["elegiveis"]):
        contados = [um for um in itens if um["pr"] == pr and not um["substituido"]]
        if any(falta.startswith((f"PR {pr} ", f"PR {pr}:")) for falta in lacunas) or not contados:
            estados[str(pr)] = "inconclusiva"
        else:
            estados[str(pr)] = "atingida" if all(um["atingiu"] for um in contados) else "fora da meta"
    return estados


def sem_avaliar(entrada, lacunas):
    return {
        "veredito": "inconclusiva",
        "lacunas": lacunas,
        "falhas_conhecidas": meta_serie.falhas_conhecidas(entrada),
        "regressoes": [],
        "numeros": None,
        "prs": {},
        "proximo_passo": {"tipo": "completar_dados", "detalhe": lacunas[0]},
        "registro": None,
    }


def avaliar(entrada):
    invalidos = meta_entrada.conferir(entrada)
    if invalidos:
        return sem_avaliar(entrada, invalidos)
    lida = meta_serie.avaliar_serie(entrada)
    itens, lacunas = lida["itens"], lida["lacunas"]
    baseline = meta_serie.resumo({**entrada["baseline"], "casos": sorted(entrada["baseline"]["casos"])})
    if any(um["baseline"] != baseline for um in entrada["historico"]):
        lacunas.append("o baseline mudou em relação ao histórico")
    numeros = meta_serie.estatisticas(lida["serie"], itens)
    achadas = regressoes(entrada, numeros, itens, lida["perdidos"])
    veredito = escolher_veredito(lacunas, achadas, itens)
    passo = proximo_passo(entrada, veredito, lida)
    return {
        "veredito": veredito,
        "lacunas": lacunas,
        "falhas_conhecidas": meta_serie.falhas_conhecidas(entrada),
        "regressoes": achadas,
        "numeros": numeros,
        "prs": por_pr(entrada, itens, lacunas),
        "proximo_passo": passo,
        "registro": {
            "dados": lida["dados"],
            "baseline": baseline,
            "veredito": veredito,
            "acao": passo["acao"] if passo["tipo"] == "propor" else None,
            "encerrado": passo.get("motivo"),
        },
    }


def texto(resultado):
    linhas = [f"Veredito: {resultado['veredito']}"]
    numeros = resultado["numeros"]
    if numeros:
        linhas.append(
            f"p50 {numero(numeros['p50'])}, p90 {numero(numeros['p90'])} (indicador), "
            f"máximo {numero(numeros['maximo'])}, mínimo {numero(numeros['minimo'])}"
        )
        parcial = " (parcial: falta dado)" if numeros["custo_parcial"] else ""
        linhas.append(
            f"Cancelamentos: {numeros['cancelamentos']}, {numeros['cancelamentos_excluidos']} de SHA substituído; "
            f"custo {numero(numeros['custo'])}{parcial}"
        )
    linhas += [f"PR {pr}: {estado}" for pr, estado in resultado["prs"].items()]
    for titulo, campo in (("Falha conhecida", "falhas_conhecidas"), ("Regressão", "regressoes"), ("Lacuna", "lacunas")):
        linhas += [f"{titulo}: {um}" for um in resultado[campo]]
    passo = resultado["proximo_passo"]
    nome = " ".join(passo[campo] for campo in ("tipo", "motivo", "acao") if campo in passo)
    linhas.append(f"Próximo passo: {nome}: {passo['detalhe']}")
    if "hipotese" in passo:
        linhas.append(f"Hipótese: {passo['hipotese']}")
    if resultado["registro"]:
        linhas.append(f"Registro para o histórico: {json.dumps(resultado['registro'], ensure_ascii=False)}")
    return "\n".join(linhas)


def main(argv=None):
    analisador = argparse.ArgumentParser(
        prog="python -m scripts.fabrica.meta",
        description="Avalia em sombra uma série contra uma meta. Só lê a entrada e imprime.",
    )
    analisador.add_argument("--entrada", required=True)
    analisador.add_argument("--json", action="store_true")
    args = analisador.parse_args(argv)
    try:
        resultado = avaliar(meta_entrada.ler_arquivo(args.entrada))
    except Falha as erro:
        print(f"✗ {erro}", file=sys.stderr)
        return 1
    print(json.dumps(resultado, ensure_ascii=False) if args.json else texto(resultado))
    return 0


if __name__ == "__main__":
    saida_utf8.configurar()
    sys.exit(main())
