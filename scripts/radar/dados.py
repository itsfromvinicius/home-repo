import json
import math
import re
from datetime import date

from scripts.coletor import guarda
from scripts.radar.fontes import Fonte

SWE = Fonte(
    "swe-bench-verified",
    "SWE-bench",
    "dado",
    "swe",
    "https://raw.githubusercontent.com/SWE-bench/swe-bench.github.io/master/data/leaderboards.json",
)
CLAUDE = Fonte(
    "precos-claude", "Anthropic", "dado", "precos", "https://platform.claude.com/docs/en/about-claude/pricing.md"
)
FONTES = (SWE, CLAUDE)
ARQUIVO = "dados.json"
PRECO = re.compile(r"\$(\d+(?:\.\d+)?) / MTok")
CABECALHO = (
    "| Model | Base input tokens | 5m cache writes | 1h cache writes | Cache hits and refreshes | Output tokens |"
)
DIA = re.compile(r"\d{4}-\d{2}-\d{2}")


def _pontuacao(linha):
    nota, dia, nome, envio = (linha.get(c) for c in ("resolved", "date", "name", "folder"))
    if type(nota) not in (int, float) or not 0 <= nota <= 100:
        return None
    if not (isinstance(dia, str) and DIA.fullmatch(dia) and all(isinstance(s, str) and s for s in (nome, envio))):
        return None
    date.fromisoformat(dia)
    return {"data": dia, "sistema": nome, "submissao": envio, "resolvidas_pct": nota}


def _swe(corpo):
    placar = next((p for p in json.loads(corpo)["leaderboards"] if p["name"] == "Verified"), {})
    pontos = {p["submissao"]: p for linha in placar.get("results", []) if (p := _pontuacao(linha))}
    return sorted(pontos.values(), key=lambda p: (p["data"], p["submissao"]))


def _preco(linha):
    campos = [c.strip() for c in linha.strip().strip("|").split("|")]
    if len(campos) != 6 or not campos[0].startswith("Claude "):
        return None
    entrada, saida = PRECO.fullmatch(campos[1]), PRECO.fullmatch(campos[-1])
    if not (entrada and saida):
        return None
    valores = [float(entrada[1]), float(saida[1])]
    if all(math.isfinite(v) for v in valores):
        return {"modelo": campos[0].split(" ([", 1)[0], "entrada_usd": valores[0], "saida_usd": valores[1]}
    return None


def _precos(corpo):
    _, achou, tabela = corpo.partition(CABECALHO)
    if not achou:
        return []
    linhas = tabela.splitlines()[1:]
    linhas = linhas[: next((i for i, l in enumerate(linhas) if not l.startswith("|")), len(linhas))]
    pontos = {p["modelo"]: p for linha in linhas if (p := _preco(linha))}
    return sorted(pontos.values(), key=lambda p: p["modelo"])


def _benchmark(corpo):
    pontos = _swe(corpo)
    if len(pontos) < 2:
        raise ValueError("Verified sem dados para comparação")
    inicio, fim = pontos[0]["data"], pontos[-1]["data"]
    return dict(
        data=fim,
        periodo=f"Submissões de {inicio} a {fim}",
        pontos=pontos,
        mede="Percentual de tarefas Verified resolvidas por sistema submetido (campo resolved)",
        licenca="CC BY-NC 4.0 (LICENSE do repositório do leaderboard)",
        ressalva="Compara agente + modelo em condições de submissão que podem variar; não compara só modelos.",
    )


def _tarifas(corpo, agora):
    pontos = _precos(corpo)
    if len(pontos) < 2:
        raise ValueError("Tabela de preço sem dados para comparação")
    return dict(
        data=agora.date().isoformat(),
        periodo="Retrato da tabela base na data de observação",
        pontos=pontos,
        mede="USD por milhão de tokens: Base input tokens e Output tokens da tabela Model pricing",
        licenca="Não diz licença de republicação; conferir termos antes de reproduzir",
        ressalva="Tarifa base, sem cache, lotes ou ferramentas; não é custo por tarefa nem série histórica.",
    )


def ler(corpo, fonte, agora):
    fato = _benchmark(corpo) if fonte.leitor == SWE.leitor else _tarifas(corpo, agora)
    return {**fato, "assunto": fonte.nome, "link": fonte.url}


def lista(pasta):
    arquivo = pasta / ARQUIVO
    return json.loads(arquivo.read_text(encoding="utf-8")) if arquivo.exists() else []


def guardar(pasta, achados):
    if not achados:
        return 0
    anteriores = {i["assunto"]: i for i in lista(pasta)}
    mudou = 0
    for item in achados:
        anterior = anteriores.get(item["assunto"])
        if anterior and {**anterior, "data": item["data"]} == item:
            continue
        anteriores[item["assunto"]] = item
        mudou += 1
    if mudou:
        registros = sorted(anteriores.values(), key=lambda i: i["assunto"])
        guarda.trocar(pasta / ARQUIVO, json.dumps(registros))
    return mudou
