import datetime as dt
import http.client
import json
import os
import re
import tempfile
import urllib.request
from pathlib import Path

from scripts.observabilidade import contrato

ETAPAS = {
    "explore": (1, "Explore"),
    "implement": (2, "Build the ticket"),
    "review": (3, "Review the pull request"),
    "implement-pr": (4, "Fix the pull request"),
    "update-branch": (5, "Run update-branch.ts"),
}
CONTAGENS = "entrada cache_escrito cache_lido saida chamadas contexto_inicio contexto_fim contexto_pico api_ms achados espera_ms"
AUSENTE = "sem leitura"


def contagem(valor):
    return valor if type(valor) is int and 0 <= valor < 2**53 else None


def instante(texto):
    return int(dt.datetime.fromisoformat(contrato.utc(texto)).timestamp() * 1000) if texto else None


def intervalo(inicio, fim):
    return fim - inicio if None not in (inicio, fim) and fim >= inicio else None


def tempos(job, nome, fim):
    etapa = next((p for p in job.get("steps", []) if p["name"] == nome), {})
    pedido, inicio = instante(job.get("created_at")), instante(job.get("started_at"))
    primeiro, ultimo = instante(etapa.get("started_at")), instante(etapa.get("completed_at"))
    return dict(
        pedido_ms=pedido,
        inicio_ms=inicio,
        fim_ms=instante(fim),
        fila_ms=intervalo(pedido, inicio),
        preparo_ms=intervalo(inicio, primeiro),
        agente_ms=intervalo(primeiro, ultimo),
        ativo_ms=intervalo(inicio, instante(fim)),
    )


def contagens(dados):
    valores = {nome: contagem(dados.get(nome)) for nome in CONTAGENS.split()}
    saida, tempo = valores["saida"], valores["api_ms"]
    valores["tabela_microusd"] = contagem(dados.get("tabela_microusd")) or None
    valores["saida_mili_por_s"] = saida * 1_000_000 // tempo if saida is not None and tempo else None
    return valores


def modelo(valor):
    if isinstance(valor, str) and re.fullmatch(r"claude-(sonnet|haiku|opus)-[0-9-]{1,16}", valor):
        return valor
    return AUSENTE


def resultado(estado, dados):
    if estado != "success":
        return "cancelado" if estado == "cancelled" else "falha"
    if dados.get("parecer") in ("limpo", "achados"):
        return dados["parecer"]
    return "sucesso"


def alvo(env):
    if env["GITHUB_JOB"] == "explore":
        lote = json.loads(env["LOTE"])
        return {"lote": len(lote), "issue": lote[0] if len(lote) == 1 else None}
    campo = "issue" if env["GITHUB_JOB"] == "implement" else "pr"
    return {campo: int(env["ALVO"])}


def medir(env, job, dados, fim):
    tipo, nome = ETAPAS[env["GITHUB_JOB"]]
    estado = env["SITUACAO"]
    metricas = contagens(dados) | tempos(job, nome, fim)
    metricas.update(
        job_tipo=tipo,
        execucao=int(env["GITHUB_RUN_ID"]),
        numero_tentativa=int(env["GITHUB_RUN_ATTEMPT"]),
        cancelamentos=int(estado == "cancelled"),
        falhas=int(estado == "failure"),
    )
    metricas.update(alvo(env))
    head = env.get("HEAD_SHA") or env.get("GITHUB_SHA", "")
    return dict(
        etapa=env["GITHUB_JOB"],
        head=head if re.fullmatch("[0-9a-f]{40}", head) else AUSENTE,
        modelo=modelo(dados.get("modelo")),
        esforco=dados.get("esforco") if dados.get("esforco") in contrato.ESFORCOS else AUSENTE,
        resultado=resultado(estado, dados),
        utc=contrato.utc(fim),
        metricas={k: v if v is not None else AUSENTE for k, v in metricas.items()},
    )


def importar(chave, repo, registro):
    m = {k: None if v == AUSENTE else v for k, v in registro["metricas"].items()}
    tentativa = contrato.opaco(chave, "tentativa", repo, m["execucao"], m["numero_tentativa"])
    numero = m.get("issue") or m.get("pr")
    ids = {}
    for campo, dominio in (("versao", "head"), ("modelo", "modelo")):
        if registro[dominio] != AUSENTE:
            ids[campo] = contrato.opaco(chave, campo, registro[dominio])
    return contrato.evento(
        chave,
        "fabrica",
        (tentativa, m["job_tipo"]),
        "job",
        papel="fabrica",
        instante=registro["utc"],
        estado="falha" if m["falhas"] or m["cancelamentos"] else "ok",
        metricas=m,
        tentativa=tentativa,
        tarefa=contrato.opaco(chave, "tarefa", repo, numero) if numero else None,
        esforco=None if registro["esforco"] == AUSENTE else registro["esforco"],
        **ids,
    )


def job_atual(env):
    repo, run, tentativa = env["GITHUB_REPOSITORY"], env["GITHUB_RUN_ID"], env["GITHUB_RUN_ATTEMPT"]
    url = f"https://api.github.com/repos/{repo}/actions/runs/{run}/attempts/{tentativa}/jobs"
    try:
        with urllib.request.urlopen(url, timeout=5) as resposta:
            jobs = json.load(resposta)["jobs"]
        return next((job for job in jobs if job["name"] in (env["GITHUB_JOB"], "etapa / " + env["GITHUB_JOB"])), {})
    except (OSError, ValueError, KeyError, http.client.HTTPException):
        return {}


def ler(arquivo, limite):
    try:
        if arquivo.is_file() and not arquivo.is_symlink() and arquivo.stat().st_size <= limite:
            dados = json.loads(arquivo.read_bytes())
            if isinstance(dados, dict):
                return dados
    except (OSError, ValueError):
        pass
    return {}


def parecer(dados):
    itens = dados.get("findings")
    eixos = (dados.get("standards"), dados.get("spec"))
    if not isinstance(itens, list) or not all(v in ("PASS", "CHANGES REQUESTED") for v in eixos):
        return {}
    return {"achados": len(itens), "parecer": "achados" if "CHANGES REQUESTED" in eixos else "limpo"}


def resumir(env, espera):
    if env.get("GITHUB_STEP_SUMMARY"):
        texto = AUSENTE if espera == AUSENTE else "{} min {} s".format(*divmod(espera // 1000, 60))
        with open(env["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as resumo:
            resumo.write(f"Tempo esperando comando: {texto}\n")


def main(env):
    fim = dt.datetime.now(dt.timezone.utc).isoformat()
    pasta = Path(env["RUNNER_TEMP"])
    dados = ler(pasta / "contagens.json", 4096)
    dados.pop("achados", None)
    dados.pop("parecer", None)
    if env["GITHUB_JOB"] == "review":
        dados.update(parecer(ler(pasta / "review-findings.json", 1_000_000)))
    evento = medir(env, job_atual(env), dados, fim)
    resumir(env, evento["metricas"]["espera_ms"])
    with tempfile.NamedTemporaryFile(mode="w", dir=pasta, suffix=".json", delete=False, encoding="utf-8") as arquivo:
        json.dump(evento, arquivo)
    with open(env["GITHUB_OUTPUT"], "a", encoding="utf-8") as saida:
        saida.write(f"arquivo={arquivo.name}\n")


if __name__ == "__main__":
    main(os.environ)
