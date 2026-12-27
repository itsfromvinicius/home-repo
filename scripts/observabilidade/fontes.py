import datetime as dt
import json
from collections import defaultdict
from itertools import groupby

from .contrato import ESFORCOS, evento, opaco, unicos, utc

TOKENS = dict(entrada="input", saida="output", cache_lido="cacheRead", cache_escrito="cacheWrite")
PRECOS = dict(opus=4, sonnet=3, astra=8, neon=3, helium=1.5)


def validar_linha(linha):
    dado = json.loads(linha)
    if not isinstance(dado, dict):
        raise ValueError("registro inválido")
    return dado


def linhas(caminho, origem, cobertura):
    n = 0
    try:
        with caminho.open("rb") as f:
            for linha in f:
                n += 1
                yield validar_linha(linha)
    except FileNotFoundError:
        cobertura[origem] = "ausente"
        return
    except (OSError, ValueError):
        raise ValueError("erro de leitura: " + origem) from None
    cobertura[origem] = "ok" if n else "ausente"


def ms(segundos):
    return round(segundos * 1000) if type(segundos) in (float, int) and segundos >= 0 else None


def minutos(valor):
    return ms(valor * 60) if type(valor) in (float, int) else None


def intervalo(inicio, fim):
    return ms((dt.datetime.fromisoformat(fim) - dt.datetime.fromisoformat(inicio)).total_seconds())


def tabela(modelo, uso):
    preco = next((v for k, v in PRECOS.items() if k in modelo.lower()), None)
    if preco is None or None in uso.values():
        return None
    return round(preco * (uso["entrada"] + 5 * uso["saida"] + 0.1 * uso["cache_lido"] + 1.25 * uso["cache_escrito"]))


def respostas(pasta, cobertura):
    arquivos = sorted(pasta.glob("*.jsonl"))
    por_worker = defaultdict(dict)
    for caminho in arquivos:
        for e in linhas(caminho, "sessao", cobertura):
            m = e.get("message") or {}
            if m.get("role") != "assistant":
                continue
            instante = utc(e["timestamp"])
            modelo = m.get("model") or ""
            esforco = m.get("thinkingLevel") if m.get("thinkingLevel") in ESFORCOS else None
            uso = {k: (m.get("usage") or {}).get(v) for k, v in TOKENS.items()}
            chave = instante, e["id"]
            valor = modelo, esforco, uso
            grupo = por_worker[caminho.stem]
            if grupo.setdefault(chave, valor) != valor:
                raise ValueError("conflito de chamada")
    cobertura["sessao"] = "ok" if por_worker else "ausente"
    return por_worker


def somar(valores):
    return sum(valores) if valores and None not in valores else None


def segmentos(chave, chamadas, janela, campos):
    inicio, fim = janela
    registros = [(t, *valor) for (t, _), valor in sorted(chamadas.items()) if inicio <= t < fim]
    for i, ((modelo, esforco), grupo) in enumerate(groupby(registros, key=lambda x: x[1:3])):
        lote = list(grupo)
        uso = {k: somar([r[3][k] for r in lote]) for k in TOKENS}
        preco = tabela(modelo, uso)
        ident = opaco(chave, "modelo", modelo) if modelo else None
        yield evento(
            chave,
            "sessao",
            [campos["tentativa"], i],
            "modelo",
            instante=lote[0][0],
            metricas=dict(uso, tabela_microusd=preco),
            modelo=ident,
            esforco=esforco,
            estado="ok" if ident and esforco else "parcial",
            **campos,
        )


def contexto(chave, m, janela, eventos):
    inicio, fim = janela
    hosts = {e.get("host") for e in eventos if e["kind"] == "spawned" and inicio <= utc(e["at"]) < fim}
    host = m.get("maquina", next(iter(hosts)) if len(hosts) == 1 else None)
    return dict(
        tentativa=opaco(chave, "tentativa", m["worker"], inicio),
        tarefa=opaco(chave, "tarefa", m["repo"], m["tarefa"]) if m.get("tarefa") else None,
        entrega=opaco(chave, "entrega", m["repo"], m["pr"]) if m.get("pr") else None,
        maquina=opaco(chave, "maquina", host) if host in ("pc", "mac", "vps") else None,
        papel="revisor" if m.get("tipo") == "review" else "worker",
    )


def tentativa(chave, m, eventos, chamadas):
    inicio, fim = utc(m["aberto"]), utc(m["fechado"])
    campos = contexto(chave, m, (inicio, fim), eventos)
    trechos = list(segmentos(chave, chamadas, (inicio, fim), campos))
    yield from trechos
    uso = {k: m.get(k) for k in TOKENS}
    confere = bool(trechos) and all(
        uso[k] is not None and uso[k] == somar([t["metricas"][k] for t in trechos]) for k in TOKENS
    )
    preco = somar([t["metricas"]["tabela_microusd"] for t in trechos]) if confere else None
    modelos = {t["modelo"] for t in trechos}
    esforcos = {t["esforco"] for t in trechos}
    medidas = dict(
        uso,
        ativo_ms=minutos(m.get("minutos")),
        total_ms=intervalo(inicio, fim),
        tabela_microusd=preco,
        pago_microusd=None,
        cota_micropontos=None,
    )
    yield evento(
        chave,
        "metricas",
        campos["tentativa"],
        "tentativa",
        instante=fim,
        metricas=medidas,
        estado="parcial",
        modelo=next(iter(modelos)) if confere and len(modelos) == 1 else None,
        esforco=next(iter(esforcos)) if confere and len(esforcos) == 1 else None,
        **campos,
    )


def ciclos(chave, linhas_pr):
    for pr in linhas_pr:
        entrega = opaco(chave, "entrega", "home-repo", pr["pr"])
        marcos, tempos = pr["marcos"], pr["min"]
        yield evento(
            chave,
            "ciclo_pr",
            entrega,
            "merge",
            instante=marcos["merge"],
            metricas=dict(total_ms=minutos(tempos.get("total"))),
            entrega=entrega,
        )
        if marcos.get("ci_verde"):
            yield evento(
                chave,
                "ciclo_pr",
                entrega,
                "ci",
                instante=marcos["ci_verde"],
                metricas=dict(ci_ms=minutos(tempos.get("ci"))),
                entrega=entrega,
            )
        for i, revisao in enumerate(marcos.get("revisoes") or []):
            resultado = {"CLEAN": "ok", "ACHADOS": "falha", "FINDINGS": "falha"}.get(
                revisao.get("veredito"), "inconclusivo"
            )
            espera = minutos(tempos.get("espera_rev")) if i == 0 else None
            yield evento(
                chave,
                "ciclo_pr",
                [entrega, i],
                "revisao",
                instante=revisao["at"],
                metricas=dict(revisao_ms=espera),
                estado=resultado,
                entrega=entrega,
            )
        if tempos.get("conserto") and marcos.get("ultimo_commit"):
            yield evento(
                chave,
                "ciclo_pr",
                entrega,
                "retrabalho",
                instante=marcos["ultimo_commit"],
                metricas=dict(duracao_ms=minutos(tempos["conserto"])),
                estado="parcial",
                entrega=entrega,
            )


def pesados(chave, registros, janelas):
    for r in registros:
        fim = utc(r["at"])
        candidatos = [c for inicio, ate, c in janelas[r["worker"]] if inicio <= fim < ate]
        campos = candidatos[0] if len(candidatos) == 1 else {}
        medidas = dict(fila_ms=ms(r.get("espera_s")), duracao_ms=ms(r.get("duracao_s")))
        estado = "ausente" if r.get("rc") is None else "falha" if r["rc"] else "ok"
        yield evento(
            chave,
            "pesado",
            [r["worker"], fim, medidas],
            "pesado",
            instante=fim,
            metricas=medidas,
            estado=estado,
            **campos,
        )


def placares(chave, pasta, cobertura):
    cobertura["placar"] = "ausente"
    for arquivo in sorted(pasta.glob("????-??-??.json")):
        p = json.loads(arquivo.read_bytes())
        fim = dt.date.fromisoformat(p["data"]) + dt.timedelta(days=1)
        fechamento = str(fim) + "T03:00:00Z"
        for r in p.get("por_conta") or []:
            pontos = r.get("pontos_estimados")
            medidas = dict(
                acordadas=r.get("acordadas"), estimativa_micropontos=round(pontos * 1e6) if pontos is not None else None
            )
            ident = [fechamento, r["conta"], r["orquestrador"]]
            yield evento(
                chave,
                "placar",
                ident,
                "placar",
                instante=fechamento,
                metricas=medidas,
                estado="parcial",
                papel="chief" if r["orquestrador"] == "chief" else "frente",
            )
            cobertura["placar"] = "ok"


def aberturas(chave, registros, eventos):
    for r in registros:
        if r.get("kind") == "spawned":
            eventos[r["worker"]].append(r)
        elif r.get("kind") == "spawn_failed":
            marca = utc(r["at"])
            ident = opaco(chave, "tentativa", r["worker"], marca)
            yield evento(
                chave,
                "events",
                ident,
                "tentativa",
                instante=marca,
                estado="falha",
                tentativa=ident,
                metricas={"falhas": 1},
            )


def ler(pasta, chave):
    cobertura, eventos, janelas = {}, defaultdict(list), defaultdict(list)
    saida = list(aberturas(chave, linhas(pasta / "events.jsonl", "events", cobertura), eventos))
    chamadas = respostas(pasta / "sessoes", cobertura)
    grupos = defaultdict(list)
    for m in linhas(pasta / "metricas.jsonl", "metricas", cobertura):
        grupos[m["worker"], utc(m["aberto"])].append(m)
    cobertura["tentativas_ambiguas"] = 0
    for (nome, inicio), grupo in grupos.items():
        m = grupo[0]
        if any(outro != m for outro in grupo) or not m.get("fechado") or utc(m["fechado"]) <= inicio:
            cobertura["tentativas_ambiguas"] += 1
            continue
        fim = utc(m["fechado"])
        janelas[nome].append((inicio, fim, contexto(chave, m, (inicio, fim), eventos[nome])))
        saida.extend(tentativa(chave, m, eventos[nome], chamadas[nome]))
    saida.extend(ciclos(chave, linhas(pasta / "_log/ciclo_pr.jsonl", "ciclo_pr", cobertura)))
    saida.extend(pesados(chave, linhas(pasta / "_log/pesado.jsonl", "pesado", cobertura), janelas))
    saida.extend(placares(chave, pasta / "_placar", cobertura))
    return unicos(saida), cobertura
