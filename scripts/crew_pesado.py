import argparse
import itertools
import json
import os
import subprocess
import sys
import time
import uuid

Fail = None
crew = None

PASSO = "pesado"
MAXIMO = 2
MEMORIA_GIB = 5
SONDA_SEGUNDOS = 5
LONGA_SEGUNDOS = 600
PASSAGEM_SEGUNDOS = LONGA_SEGUNDOS
AJUDA = (
    "run a heavy command (render, montar, conferir, Whisper) when the machine has room: waits by itself for MemAvailable and a free slot, "
    "runs it under systemd-run with a memory cap, and logs wait and duration; `--prioridade dono` goes first (a queue ticket is a file in state/crew/_pesado). "
    "Nothing starts while a collection or a post is running. One run past 10 min stops counting as a slot while the load allows. "
    "A run whose own --max is full lets runs of the same priority pass for 10 min, then holds the line"
)


def pasta():
    return os.path.join(crew.STATE, "_pesado")


def memoria_livre_gib():
    with open("/proc/meminfo") as f:
        for linha in f:
            if linha.startswith("MemAvailable:"):
                return int(linha.split()[1]) / 1048576
    return 0


def vivo(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    return True


def fichas():
    saida = []
    for nome in sorted(os.listdir(pasta())) if os.path.isdir(pasta()) else []:
        if not nome.endswith(".json"):
            continue
        caminho = os.path.join(pasta(), nome)
        try:
            with open(caminho, encoding="utf-8") as f:
                ficha = json.load(f)
        except (OSError, ValueError):
            continue
        if vivo(ficha.get("filho") or ficha["pid"]):
            saida.append(ficha)
        else:
            os.remove(caminho)
    return saida


def ordem(ficha):
    return (ficha["prioridade"] != "dono", ficha["em"], ficha["id"])


def gravar(ficha):
    caminho = os.path.join(pasta(), ficha["id"] + ".json")
    with open(caminho + ".novo", "w", encoding="utf-8") as f:
        json.dump(ficha, f)
    os.replace(caminho + ".novo", caminho)


def carga_permite():
    return os.getloadavg()[1] <= crew.module("crew_fila").CARGA_MAXIMA


def vagas(rodando, maximo):
    agora = time.time()
    longa = any(agora - x.get("comeco", agora) > LONGA_SEGUNDOS for x in rodando)
    return maximo + 1 if longa and maximo >= MAXIMO and carga_permite() else maximo


def avisar_a_espera(ficha, em_andamento):
    if em_andamento and not ficha.get("avisada"):
        ficha["avisada"] = True
        sys.stderr.write(f"crew: esperando a coleta ou o post acabar: {', '.join(em_andamento)}\n")
    return bool(em_andamento)


def trava_da_vez():
    return crew.module("crew_fila").trancar(os.path.join(pasta(), "vez.json"), PASSO, "a vez das rodadas pesadas")


def cabe(rodando, limite):
    return len(rodando) < vagas(rodando, limite)


def deixa_passar(da_frente, ficha, rodando):
    if "sem_vaga_desde" not in da_frente or da_frente["prioridade"] != ficha["prioridade"]:
        return False
    no_prazo = time.time() - da_frente["sem_vaga_desde"] < PASSAGEM_SEGUNDOS
    return no_prazo and not cabe(rodando, da_frente["limite"])


def marcar_sem_vaga(ficha, maximo):
    if "sem_vaga_desde" not in ficha:
        ficha.update(limite=maximo, sem_vaga_desde=time.time())
        gravar(ficha)


def minha_vez(ficha, maximo, minimo_gib):
    with trava_da_vez():
        todas = fichas()
        rodando = [x for x in todas if x["estado"] == "roda"]
        if any(x.get("leve") for x in rodando):
            return False
        esperando = sorted((x for x in todas if x["estado"] == "espera"), key=ordem)
        na_frente = itertools.takewhile(lambda x: x["id"] != ficha["id"], esperando)
        if not all(deixa_passar(x, ficha, rodando) for x in na_frente):
            return False
        if not cabe(rodando, maximo):
            marcar_sem_vaga(ficha, maximo)
            return False
        if memoria_livre_gib() < minimo_gib:
            return False
        if avisar_a_espera(ficha, crew.module("crew_coletas").em_andamento()):
            return False
        ficha.update(estado="roda", comeco=time.time())
        gravar(ficha)
        return True


def envolver(comando, dono):
    cpu = ["-p", "CPUWeight=1000"] if dono else []
    return (
        ["nice", "-n", "5" if dono else "19", "systemd-run", "--user", "--scope", "-q", "-p", "MemoryMax=3G"]
        + cpu
        + ["--"]
        + comando
    )


def registrar_rodada(ficha, espera, duracao, rc):
    linha = dict(
        at=crew.now(),
        worker=ficha["worker"],
        prioridade=ficha["prioridade"],
        comando=ficha["comando"],
        espera_s=espera,
        duracao_s=duracao,
        rc=rc,
    )
    os.makedirs(os.path.join(crew.STATE, "_log"), exist_ok=True)
    with open(os.path.join(crew.STATE, "_log", "pesado.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(linha, ensure_ascii=False) + "\n")
    crew.emit("pesado", ficha["worker"], prioridade=ficha["prioridade"], espera_s=espera, duracao_s=duracao, rc=rc)


def rodar(comando, prioridade, maximo, minimo_gib):
    dono = prioridade == "dono"
    ficha = dict(
        id=uuid.uuid4().hex,
        pid=os.getpid(),
        em=time.time(),
        estado="espera",
        aceita_leve=True,
        prioridade=prioridade,
        comando=os.path.basename(comando[0]),
        worker=os.environ.get("CREW_AGENT_NAME") or "chief",
    )
    os.makedirs(pasta(), exist_ok=True)
    gravar(ficha)
    try:
        while not minha_vez(ficha, maximo, minimo_gib):
            time.sleep(SONDA_SEGUNDOS)
        comeco = time.time()
        espera = round(comeco - ficha["em"])
        filho = subprocess.Popen(
            envolver(comando, dono),
            env={**os.environ, "CREW_PESADO_ID": ficha["id"], "CREW_PESADO_ESPERA_S": str(espera)},
        )
        ficha["filho"] = filho.pid
        gravar(ficha)
        rc = filho.wait()
        rc = 128 - rc if rc < 0 else rc
        registrar_rodada(ficha, espera, round(time.time() - comeco), rc)
        return rc
    finally:
        try:
            os.remove(os.path.join(pasta(), ficha["id"] + ".json"))
        except OSError:
            pass


def comando(a):
    cmd = a.comando[1:] if a.comando[:1] == ["--"] else a.comando
    if not cmd:
        raise Fail(PASSO, "dê o comando depois de `--`: crew.py pesado -- <comando>")
    motivo = crew.module("crew_suite").recusa_do_argv(cmd, os.getcwd(), crew.STATE)
    if motivo:
        raise Fail(PASSO, motivo)
    maximo = a.max or int(os.environ.get("CREW_PESADO_MAX") or MAXIMO)
    minimo = float(os.environ.get("CREW_PESADO_MEM_GIB") or MEMORIA_GIB)
    sys.exit(rodar(cmd, a.prioridade or "normal", maximo, minimo))


def registrar(sub):
    s = sub.add_parser(PASSO, help=AJUDA)
    s.add_argument(
        "--prioridade", choices=("dono",), help="something the owner is waiting for: goes first in line, with more CPU"
    )
    s.add_argument(
        "--max",
        type=int,
        help="heavy runs at the same time (default 2, or CREW_PESADO_MAX); below 2 it is exact, with no extra slot for a long run",
    )
    s.add_argument("comando", nargs=argparse.REMAINDER, help="after `--`: the command")
    s.set_defaults(fn=comando)
    leve = sub.add_parser("leve", help="um teste unitário de revisão, um por vez, com 256 MiB e 45 s")
    leve.add_argument("alvo", help="módulo, classe ou método de unittest da lista de scripts/crew_leve.py")
    leve.set_defaults(fn=lambda a: crew.module("crew_leve").comando(a))
