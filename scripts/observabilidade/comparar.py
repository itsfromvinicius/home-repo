import math
import statistics
from collections import Counter, defaultdict

from .contrato import ETAPAS, unicos

DIMENSOES = ("tarefa", "modelo", "maquina", "papel")
CUSTOS = ("pago_microusd", "tabela_microusd", "cota_micropontos")


def distribuicao(valores):
    amostra = sorted(v for v in valores if v is not None)
    n = len(amostra)
    return dict(
        n=n,
        sem_dado=len(valores) - n,
        mediana=statistics.median(amostra) if n else None,
        p90=amostra[math.ceil(0.9 * n) - 1] if n else None,
    )


def custos(tentativas, aceitas):
    resultado = {}
    for k in CUSTOS:
        valores = [t["metricas"].get(k) for t in tentativas]
        if not aceitas or None in valores:
            resultado[k] = None
        else:
            resultado[k] = sum(valores) / len(aceitas)
    return resultado


def grupo(tentativas, relacionadas):
    aceitas = {e["entrega"] for e in relacionadas if e["etapa"] == "aceita" and e["estado"] == "ok" and e["entrega"]}
    medidas = {}
    for k in ("total_ms", "ativo_ms", "entrada", "saida", "cache_lido", "cache_escrito", *CUSTOS):
        medidas[k] = distribuicao([t["metricas"].get(k) for t in tentativas])
    for etapa, campo, nome in [
        ("pesado", "fila_ms", "fila_pesado_ms"),
        ("ci", "ci_ms", "ci_ms"),
        ("revisao", "revisao_ms", "espera_revisao_ms"),
        ("merge", "total_ms", "ciclo_pr_ms"),
    ]:
        medidas[nome] = distribuicao([r["metricas"].get(campo) for r in relacionadas if r["etapa"] == etapa])
    return dict(
        tentativas=len(tentativas),
        aceitas_observadas=len(aceitas) or None,
        falhas_observadas=sum(t["estado"] == "falha" for t in tentativas) or None,
        custo_por_aceita=custos(tentativas, aceitas),
        medidas=medidas,
    )


def destino(e, por_id, donos):
    if e["tentativa"] in por_id:
        valor, entrega = por_id[e["tentativa"]]
        if e["entrega"] and e["entrega"] != entrega:
            raise ValueError("entrega incompatível com a tentativa")
        return valor
    grupos = donos.get(e["entrega"], ())
    return next(iter(grupos)) if len(grupos) == 1 else None


def agrupar(dados, por):
    grupos, donos, anexos = defaultdict(list), defaultdict(set), defaultdict(list)
    por_id = {}
    for e in dados:
        if e["etapa"] == "tentativa" and e["tentativa"]:
            valor = e.get(por) or "sem_cobertura"
            grupos[valor].append(e)
            if e["tentativa"] in por_id:
                raise ValueError("tentativa com dois fechamentos")
            por_id[e["tentativa"]] = valor, e["entrega"]
            if e["entrega"]:
                donos[e["entrega"]].add(valor)
    for e in dados:
        valor = destino(e, por_id, donos)
        if valor is not None:
            anexos[valor].append(e)
    return grupos, donos, anexos


def orquestracao(dados):
    grupos = defaultdict(list)
    for e in dados:
        if e["origem"] == "placar" and e["papel"] in ("chief", "frente"):
            grupos[e["papel"]].append(e["metricas"])
    return {
        papel: {k: distribuicao([m.get(k) for m in linhas]) for k in ("acordadas", "estimativa_micropontos")}
        for papel, linhas in grupos.items()
    }


def comparar(eventos, por):
    if por not in DIMENSOES:
        raise ValueError("dimensão inválida")
    dados = unicos(eventos)
    if any(e["origem"] == "fixture" for e in dados) and any(e["origem"] != "fixture" for e in dados):
        raise ValueError("fixture misturada com histórico real")
    grupos, donos, anexos = agrupar(dados, por)
    etapas = Counter(e["etapa"] for e in dados)
    return dict(
        por=por,
        placar_por_linha=orquestracao(dados),
        etapas={k: etapas.get(k) for k in ETAPAS},
        entregas_multigrupo=sum(len(g) > 1 for g in donos.values()),
        grupos={k: grupo(v, anexos[k]) for k, v in sorted(grupos.items())},
    )
