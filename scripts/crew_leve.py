import os
import re
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

Fail = None
crew = None

UNITARIOS = (
    "scripts.test_crew_leve",
    "scripts.test_crew_log",
    "scripts.test_crew_pronto",
    "scripts.test_crew_coletas",
    "scripts.test_robo_prioridade",
)
TETO_MIB = 256
FOLGA_MIB = 2048
ESPERA = "espera_leve"
UNIDADE = "crew-revisao-leve.service"


def pesado():
    return crew.module("crew_pesado")


def validar(alvo):
    modulo = ".".join(alvo.split(".")[:2])
    if modulo not in UNITARIOS or not re.fullmatch(r"scripts\.test_\w+(?:\.[A-Z]\w*(?:\.test_\w+)?)?", alvo):
        raise Fail("leve", f"só unitários de {', '.join(UNITARIOS)}; para os demais use pesado ou Actions")
    arquivo = Path(modulo.replace(".", "/") + ".py")
    if not arquivo.is_file() or arquivo.resolve() != Path.cwd() / arquivo:
        raise Fail("leve", "rode na raiz da cópia que vai revisar, com o arquivo de teste nela")


def entrar(alvo):
    pasta = os.getcwd()
    with pesado().trava_da_vez():
        for outra in pesado().fichas():
            if outra.get("pasta") == pasta and outra.get("alvo") == alvo:
                raise Fail("leve", f"este teste já está na fila ou rodando: {outra['id']}")
        ficha = dict(
            id=uuid.uuid4().hex,
            pid=os.getpid(),
            em=time.time(),
            estado=ESPERA,
            prioridade="normal",
            leve=True,
            alvo=alvo,
            pasta=pasta,
            comando="unittest",
            worker=os.environ.get("CREW_AGENT_NAME") or "chief",
        )
        pesado().gravar(ficha)
        return ficha


def conferir_migracao():
    if not Path(crew.STATE, "leve-v1.ok").is_file():
        raise Fail("leve", "via desligada até comprovar a migração")
    with pesado().trava_da_vez():
        if any(not (f.get("leve") or f.get("aceita_leve")) for f in pesado().fichas()):
            raise Fail("leve", "ainda há rodada antiga; espere terminar sem remover pedidos")


def barrar_sonda_antiga(ficha):
    barreira = dict(ficha, id=ficha["id"] + "-vez", estado="espera", prioridade="dono", em=0)
    pesado().gravar(barreira)


def reservar(ficha):
    with pesado().trava_da_vez():
        todas = pesado().fichas()
        leves = [x for x in todas if x["estado"] == ESPERA]
        if not leves or min(leves, key=pesado().ordem)["id"] != ficha["id"]:
            return False
        if any(x["estado"] == "roda" for x in todas) or crew.module("crew_coletas").em_andamento():
            return False
        livre = pesado().memoria_livre_gib()
        if livre * 1024 < FOLGA_MIB + TETO_MIB:
            return False
        if livre >= pesado().MEMORIA_GIB and any(x["estado"] == "espera" for x in todas):
            return False
        if not Path(crew.STATE, "leve-v1.ok").is_file():
            raise Fail("leve", "via desligada")
        barrar_sonda_antiga(ficha)
        ficha.update(estado="roda", comeco=time.time())
        pesado().gravar(ficha)
        return True


def sair(ficha):
    for final in (".json", "-vez.json"):
        Path(pesado().pasta(), ficha["id"] + final).unlink(missing_ok=True)


def envolver(alvo, casa):
    limites = (
        "CPUQuota=50%",
        "CPUWeight=10",
        "Nice=19",
        f"MemoryMax={TETO_MIB}M",
        "MemorySwapMax=0",
        "TasksMax=1",
        "RuntimeMaxSec=45s",
        "TimeoutStopSec=3s",
        "KillMode=control-group",
        "OOMPolicy=kill",
        "NoNewPrivileges=yes",
        "SystemCallFilter=~@network-io",
    )
    return [
        "systemd-run",
        "--user",
        "--wait",
        "--pipe",
        "--collect",
        "--same-dir",
        "--quiet",
        f"--unit={UNIDADE}",
        f"--setenv=HOME={casa}",
        *(arg for limite in limites for arg in ("-p", limite)),
        "--",
        sys.executable,
        "-BEs",
        "-m",
        "unittest",
        "-f",
        alvo,
    ]


def registrar(ficha, rc):
    caminho = Path(crew.STATE, "_log/leve.jsonl")
    linha = {campo: ficha[campo] for campo in ("id", "alvo", "pasta", "worker")}
    linha.update(
        at=crew.now(),
        rc=rc,
        espera_s=round(ficha["comeco"] - ficha["em"]),
        duracao_s=round(time.time() - ficha["comeco"]),
    )
    crew.module("crew_registro").acrescentar(caminho, [linha])
    if rc:
        sys.stderr.write(
            f"A prova falhou. Pedido {ficha['id']} em {caminho}; não repeti. "
            f"Se excedeu o limite, use Actions ou crew.py pesado -- python -m unittest -f {ficha['alvo']}\n"
        )


def executar(ficha):
    rc = 1
    try:
        with tempfile.TemporaryDirectory() as casa, subprocess.Popen(envolver(ficha["alvo"], casa)) as filho:
            ficha["filho"] = filho.pid
            barrar_sonda_antiga(ficha)
            pesado().gravar(ficha)
            rc = filho.wait()
            rc = 128 - rc if rc < 0 else rc
            return rc
    except OSError as erro:
        raise Fail("leve", f"não consegui executar com os limites: {erro}") from erro
    finally:
        registrar(ficha, rc)


def rodar(alvo):
    validar(alvo)
    conferir_migracao()
    ficha = entrar(alvo)
    try:
        while not reservar(ficha):
            time.sleep(1)
        return executar(ficha)
    finally:
        sair(ficha)


def comando(a):
    if os.environ.get("CREW_PESADO_ID"):
        raise Fail("leve", "chame leve diretamente, não de dentro de pesado")
    if Path(crew.ROOT, ".git").is_file() and not os.environ.get("CREW_STATE_DIR"):
        raise Fail("leve", "use python ~/home-repo/scripts/crew.py leve na worktree para compartilhar a mesma fila")
    git = ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"]
    if crew.run("leve", git) != crew.run("leve", git, cwd=crew.ROOT):
        raise Fail("leve", "rode na raiz de uma worktree do home-repo")
    sys.exit(rodar(a.alvo))
