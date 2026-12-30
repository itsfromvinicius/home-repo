import json
import os
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from scripts import agy_contas, crew, crew_cota

VALIDADE = 5 * 60
PRAZO = 12
LOGIN_AGY = ".gemini/antigravity-cli/antigravity-oauth-token-unified"


def _ler(comando, ambiente=None):
    try:
        feito = subprocess.run(
            comando,
            env=ambiente,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=PRAZO,
        )
        dados = json.loads(feito.stdout)
        return dados if isinstance(dados, dict) else {}
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {}


def _objetos(lista):
    return [v for v in lista if isinstance(v, dict)] if isinstance(lista, list) else []


def _campo(dados, *caminho):
    for nome in caminho:
        if not isinstance(dados, dict):
            return None
        dados = dados.get(nome)
    return dados


def _numero(valor, teto=100):
    return type(valor) in (float, int) and 0 <= valor <= teto


def _gemini(casa):
    resposta = _ler([str(Path(casa, "bin", "agy")), "usage", "--json"], agy_contas.ambiente(casa))
    grupos = _campo(resposta, "command", "data", "groups") if resposta.get("status") == "SUCCESS" else []
    usos = {}
    for grupo in _objetos(grupos):
        for janela in _objetos(grupo.get("buckets")):
            sobra = janela.get("remaining_fraction")
            if janela.get("id") in ("gemini-weekly", "gemini-5h") and not janela.get("disabled") and _numero(sobra, 1):
                usos[janela["id"]] = round(100 - sobra * 100)
    return {"semana": usos.get("gemini-weekly"), "horas": usos.get("gemini-5h")}


def _uso(conta, janela):
    estado = conta.get("state") or {}
    if not isinstance(estado, dict) or estado.get("stale") or estado.get("status", "fresh") != "fresh":
        return None
    for medida in _objetos(conta.get("windows")):
        if medida.get("id") != janela:
            continue
        if _numero(medida.get("percentUsed")):
            return medida["percentUsed"]
        if _numero(medida.get("percentRemaining")):
            return 100 - medida["percentRemaining"]
    return None


def _claude(contas, logins, pasta):
    semanas = [_uso(c, "seven_day") for c in contas if c.get("provider") == "claude" and not c.get("notSetUp")]
    if not semanas:
        semanas = [None for c in logins if c.get("provider") == "claude" and _fontes(c)]
    if semanas and semanas[0] is not None:
        return semanas
    ponte = crew.file_state(pasta / "_cota.json")
    if isinstance(ponte, dict) and not crew_cota.velha(ponte):
        valor = _campo(ponte, "janelas", "7d", "usado")
        if _numero(valor):
            return [round(valor), *semanas[1:]]
    return semanas


def _logins(axi):
    dados = _ler([axi, "auth", "--provider", "claude,codex", "--json"])
    return _objetos(dados.get("auth"))


def _fontes(conta):
    return [
        f["source"]
        for f in _objetos(conta.get("sources"))
        if f.get("status") in ("available", "expired") and isinstance(f.get("source"), str)
    ]


def _chaves_codex(logins):
    chaves = set()
    for conta in logins:
        if conta.get("provider") != "codex":
            continue
        for nome in _fontes(conta):
            if nome == "auth-json":
                chaves.add("codex-home")
            elif nome == "pi:openai-codex" or nome.startswith("pi:openai-codex-"):
                chaves.add(nome.removeprefix("pi:"))
    return chaves


def _cotas(axi, provedores="claude,codex", ambiente=None):
    dados = _ler([axi, "--provider", provedores, "--json", "--no-credential-refresh", "--max-age", "0"], ambiente)
    return _objetos(dados.get("providers"))


def _por_chave(contas):
    return {k: c for c in contas if c.get("provider") == "codex" for k in c.get("accountKeys", [])}


def _codex(axi, contas, logins):
    chaves = _chaves_codex(logins)
    medidas = _por_chave(contas)
    if "openai-codex" in chaves and not medidas:
        chaves.discard("codex-home")
    if "openai-codex" in chaves and "openai-codex" not in medidas and "codex-home" in medidas:
        with tempfile.TemporaryDirectory() as vazio:
            medidas.update(_por_chave(_cotas(axi, "codex", dict(os.environ, CODEX_HOME=vazio))))
    leituras = []
    vistas = set()
    for chave in sorted(chaves, key=lambda nome: (nome != "openai-codex", nome)):
        if chave not in vistas:
            conta = medidas.get(chave, {})
            leituras.append(dict(semana=_uso(conta, "weekly"), horas=_uso(conta, "five_hour")))
            vistas.update(conta.get("accountKeys", []))
    return leituras


def _medir(pasta):
    axi = shutil.which("quota-axi")
    with ThreadPoolExecutor() as pool:
        gemini = [pool.submit(_gemini, casa) for casa in agy_contas.CONTAS if Path(casa, LOGIN_AGY).is_file()]
        autenticacao = pool.submit(_logins, axi) if axi else None
        contas = _cotas(axi) if axi else []
        logins = autenticacao.result() if autenticacao else []
        return dict(
            claude=_claude(contas, logins, pasta),
            codex=_codex(axi, contas, logins),
            gemini=[g.result() for g in gemini],
        )


def pasta_comum():
    ficha = os.environ.get("CREW_STATE_FILE")
    if ficha and not os.environ.get("CREW_STATE_DIR"):
        return Path(ficha).parent.parent
    return Path(crew.STATE)


def leitura(pasta):
    arquivo = pasta / "_cota-inline.json"
    with crew.module("crew_fila").trancar(str(arquivo), "cota", "a leitura do rodapé"):
        anterior = crew.file_state(arquivo)
        agora = time.time()
        inicio = _campo(anterior, "at")
        if _numero(inicio, agora) and inicio + VALIDADE == anterior.get("ate") and agora < anterior["ate"]:
            return anterior
        nova = dict(at=agora, ate=agora + VALIDADE, **_medir(pasta))
        crew.write_text(arquivo, json.dumps(nova))
        return nova


if __name__ == "__main__":
    print(json.dumps(leitura(pasta_comum())))
