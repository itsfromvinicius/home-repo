import argparse
import contextlib
import json
import os
import signal
import subprocess
import sys
import uuid

Fail = None
crew = None

PASSO = "avise"
LIMITE_MINUTOS = 90
ABRIR_SEGUNDOS = 120
LOG_DIAS = 7
DEU_CERTO = "acabou, deu certo"
CONFIRA = " Confira o que já foi feito antes de repetir"
AJUDA = (
    "run a command in the background and notify the caller when it ends, with exit code and log path; returns at once. "
    "For CI, a merge, a suite, a render (`avise -- crew.py pesado -- ...`). "
    "The notice never carries the command or its output"
)


def pasta():
    return os.path.join(crew.STATE, "_avise")


def caminho(ident, sufixo):
    return os.path.join(pasta(), "%s.%s" % (ident, sufixo))


def fichas():
    nomes = sorted(os.listdir(pasta())) if os.path.isdir(pasta()) else []
    return [
        ficha
        for ficha in (crew.file_state(os.path.join(pasta(), nome)) for nome in nomes if nome.endswith(".json"))
        if ficha
    ]


def so_do_dono(alvo, modos):
    return os.open(alvo, modos, 0o600)


def gravar(ficha):
    novo = caminho(ficha["id"], "tmp")
    with open(novo, "w", encoding="utf-8", opener=so_do_dono) as f:
        json.dump(ficha, f, ensure_ascii=False)
    os.replace(novo, caminho(ficha["id"], "json"))


def processo(pid):
    try:
        with open("/proc/%d/stat" % pid, encoding="utf-8", errors="replace") as f:
            campos = f.read().rpartition(")")[2].split()
    except OSError:
        return dict(pid=pid, nasceu=None)
    return dict(pid=pid, nasceu=None if campos[0] in "ZX" else campos[19])


def vivo(visto):
    if visto["nasceu"] is None:
        return not os.path.isdir("/proc/self") and crew.module("crew_causa").vivo(visto["pid"])
    return processo(visto["pid"]) == visto


def acordar_worker(ficha, aviso):
    nome = ficha["worker"]
    with crew.module("crew_troca").trancado(nome, "retomar") as livre:
        if not livre:
            return False
        meta = crew.read_meta(nome)
        if meta.get("closed") or meta["started"] != ficha["started"]:
            return True
        recibo = crew.module("crew_recibo")
        cod = recibo.codigo("avise", ficha["id"], nome, ficha["started"], aviso)
        if recibo.entrou_worker(meta, cod):
            return True
        visto = crew.file_state(meta["state_file"])
        if visto.get("state") not in ("idle", "working") or crew.module("crew_causa").morto(visto):
            return False
        if ficha.get("enviado") == cod and visto["state"] == "working":
            return False
        crew.send("prompt", meta["pane"], aviso + " (" + recibo.marca(cod) + ")")
        if recibo.entrou_worker(meta, cod):
            return True
        gravar(dict(ficha, enviado=cod))
        return False


def contar(ficha, texto):
    linha = "%s: %s. Log: %s" % (ficha["nome"], texto, caminho(ficha["id"], "log"))
    if ficha.get("worker"):
        return acordar_worker(ficha, "[time] " + linha)
    chefes = crew.module("crew_chefes")
    chefe = chefes.caixa_viva(ficha.get("chefe"))
    if (
        texto == DEU_CERTO
        and chefe == chefes.SUPERIOR
        and (ficha.get("de_outro") or crew.module("crew_filtro").ligado())
    ):
        crew.module("crew_vigia").anotar(["- " + linha])
    else:
        crew.tell_chief(crew.module("crew_conversa").chief_pane(), "[time] " + linha, chefe)
    return True


def encerrar(ficha, desfecho):
    with contextlib.suppress(OSError):
        ficha = dict(ficha, desfecho=desfecho)
        gravar(ficha)
    if not contar(ficha, desfecho):
        return
    with contextlib.suppress(FileNotFoundError):
        os.remove(caminho(ficha["id"], "json"))


def matar(filho):
    try:
        os.killpg(filho.pid, signal.SIGTERM)
        filho.wait(10)
    except subprocess.TimeoutExpired:
        os.killpg(filho.pid, signal.SIGKILL)
        filho.wait()
    except ProcessLookupError:
        filho.wait()


def esperar(filho, ficha):
    try:
        rc = filho.wait(ficha["limite"] * 60)
    except subprocess.TimeoutExpired:
        matar(filho)
        return "CORTADO no limite de %g min.%s" % (ficha["limite"], CONFIRA)
    return DEU_CERTO if rc == 0 else "acabou, FALHOU (código %d)" % rc


def executar(ident, cmd):
    ficha = dict(crew.file_state(caminho(ident, "json")), vigilante=processo(os.getpid()))
    gravar(ficha)
    with open(caminho(ident, "log"), "w", encoding="utf-8", opener=so_do_dono) as log:
        try:
            filho = subprocess.Popen(
                cmd, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True
            )
        except OSError as e:
            encerrar(ficha, "não abriu (%s)" % e.strerror)
            return
        ficha["filho"] = processo(filho.pid)
        gravar(ficha)
        desfecho = esperar(filho, ficha)
    encerrar(ficha, desfecho)


def destinatario():
    worker = os.environ.get("CREW_AGENT_NAME")
    if worker:
        destino = dict(worker=worker, started=crew.read_meta(worker)["started"])
        return destino, f"quando acabar, o aviso acorda {worker} na sessão atual"
    chefes = crew.module("crew_chefes")
    chefe, outro = chefes.quem_sou(), de_outro()
    depois = (
        "só a falha avisa o chief; se der certo, fica em resumo.md"
        if outro and chefe == chefes.SUPERIOR
        else "siga com o dono; o aviso chega sozinho quando acabar"
    )
    return dict(chefe=chefe, de_outro=outro), depois


def comando(a):
    if a.executar:
        executar(a.executar, json.load(sys.stdin))
        return None
    cmd = a.comando[1:] if a.comando[:1] == ["--"] else a.comando
    if not cmd:
        raise Fail(PASSO, 'dê o comando depois de `--`: crew.py avise --nome "o que é" -- <comando>')
    if a.limite <= 0:
        raise Fail(PASSO, "--limite precisa ser maior que zero")
    ident = uuid.uuid4().hex[:8]
    os.makedirs(pasta(), exist_ok=True)
    os.chmod(pasta(), 0o700)
    destino, depois = destinatario()
    gravar(dict(id=ident, nome=a.nome or "comando sem nome", limite=a.limite, em=crew.now(), **destino))
    pid = abrir(ident, cmd)
    vigia = {} if "worker" in destino else vigiar()
    return dict(ok=True, id=ident, pid=pid, log=caminho(ident, "log"), next=depois, **vigia)


def de_outro():
    painel = crew.module("crew_conversa").chief_pane()
    return bool(painel) and os.environ.get("HERDR_PANE_ID") != painel


def abrir(ident, cmd):
    vigilante = subprocess.Popen(
        [sys.executable, os.path.join(crew.ROOT, "scripts", "crew.py"), PASSO, "--executar", ident],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    with vigilante.stdin as entrada:
        entrada.write(json.dumps(cmd).encode())
    return vigilante.pid


def vigiar():
    try:
        crew.module("crew_fila").ligar_o_vigia()
    except Fail as e:
        return dict(vigia_erro=e.error)
    return {}


def laudo(ficha, agora):
    if ficha.get("desfecho"):
        return ficha["desfecho"]
    if not ficha.get("vigilante"):
        return (
            "não chegou a começar" if agora - os.path.getmtime(caminho(ficha["id"], "json")) > ABRIR_SEGUNDOS else None
        )
    if not ficha.get("filho"):
        return "não sei se o comando chegou a rodar: quem o vigiava caiu na largada.%s" % CONFIRA
    if not vivo(ficha["filho"]):
        return "MORREU ou acabou sem registrar o resultado: quem o vigiava caiu, e o comando não roda mais.%s" % CONFIRA
    return None


def conferir(vista, agora):
    if vista.get("vigilante") and vivo(vista["vigilante"]):
        return
    ficha = crew.file_state(caminho(vista["id"], "json"))
    if not ficha or ficha.get("vigilante") != vista.get("vigilante"):
        return
    desfecho = laudo(ficha, agora)
    if desfecho:
        encerrar(ficha, desfecho)
    elif ficha.get("filho") and not ficha.get("solto"):
        if contar(
            ficha,
            "não sei o resultado: quem o vigiava caiu, mas o comando ainda roda (pid %d).%s; aviso de novo quando ele parar"
            % (ficha["filho"]["pid"], CONFIRA),
        ):
            gravar(dict(ficha, solto=True))


def rodada():
    agora, abertas, erros = crew.time.time(), fichas(), []
    for ficha in abertas:
        try:
            conferir(ficha, agora)
        except (OSError, Fail) as e:
            erros.append(str(e))
    limpar({ficha["id"] for ficha in abertas}, agora)
    return "; ".join(erros) or None


def limpar(abertas, agora):
    for nome in os.listdir(pasta()) if os.path.isdir(pasta()) else []:
        log = os.path.join(pasta(), nome)
        if nome.endswith(".log") and nome[:-4] not in abertas and agora - os.path.getmtime(log) > LOG_DIAS * 86400:
            os.remove(log)


def registrar(sub):
    s = sub.add_parser(PASSO, help=AJUDA)
    s.add_argument("--nome", help="what it is, for the notice (without it the notice says only `comando sem nome`)")
    s.add_argument(
        "--limite",
        type=float,
        default=LIMITE_MINUTOS,
        help="minutes before it is killed and reported as cut (default %d)" % LIMITE_MINUTOS,
    )
    s.add_argument("--executar", help=argparse.SUPPRESS)
    s.add_argument("comando", nargs=argparse.REMAINDER, help="after `--`: the command")
    s.set_defaults(fn=comando)
