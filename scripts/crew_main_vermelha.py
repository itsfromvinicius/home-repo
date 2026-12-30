import json
import os
import re
import subprocess
import time

Fail = None
crew = None

INTERVALO = 300
JANELA = 100
CAMPOS = "conclusion,url,displayTitle,databaseId"
PRIMEIRO_TESTE = re.compile(r"(?:ERROR|FAIL): (test\w+ \([\w.]+\))")


def gh(*args):
    try:
        feito = subprocess.run(["gh"] + list(args), cwd=crew.ROOT, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Fail("gh", str(e)) from e
    if feito.returncode != 0:
        raise Fail("gh", (feito.stdout + feito.stderr).strip())
    return feito.stdout


def ultimo_freios():
    saida = gh(
        "run",
        "list",
        "--branch",
        "main",
        "--workflow",
        "Freios",
        "--status",
        "completed",
        "-L",
        str(JANELA),
        "--json",
        CAMPOS,
    )
    try:
        execucoes = json.loads(saida)
    except ValueError as e:
        raise Fail("gh", "resposta que não é JSON: %s" % saida[:200]) from e
    conclusivas = [run for run in execucoes if run["conclusion"] in ("success", "failure")]
    return max(conclusivas, key=lambda run: run["databaseId"], default=None)


def primeiro_teste(run):
    try:
        achado = PRIMEIRO_TESTE.search(gh("run", "view", str(run), "--log-failed"))
    except Fail:
        return None
    return achado.group(1) if achado else None


def rodada(agora=None):
    agora = time.time() if agora is None else agora
    caminho = os.path.join(crew.STATE, "main_vermelha.json")
    estado = crew.file_state(caminho)
    if agora - estado.get("t", 0) < INTERVALO:
        return None
    estado["t"] = agora
    os.makedirs(crew.STATE, exist_ok=True)
    crew.write_text(caminho, json.dumps(estado))
    run = ultimo_freios()
    if run and run["databaseId"] >= estado.get("run", 0):
        vermelha = run["conclusion"] == "failure"
        if vermelha != estado.get("vermelha", False):
            if vermelha:
                crew.emit(
                    "main_vermelha",
                    "main",
                    url=run["url"],
                    titulo=run["displayTitle"],
                    teste=primeiro_teste(run["databaseId"]),
                )
            else:
                crew.emit("main_verde", "main", url=run["url"])
        estado.update(vermelha=vermelha, run=run["databaseId"])
    crew.write_text(caminho, json.dumps(estado))
    return None
