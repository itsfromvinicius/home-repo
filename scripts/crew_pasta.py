import contextlib
import os
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import types
from unittest import mock

Fail = None
crew = None

SEM_MANUTENCAO = "[maintenance]\n\tauto = false\n[gc]\n\tauto = 0\n[receive]\n\tautogc = false\n"


def liberar(funcao, alvo, _):
    os.chmod(alvo, stat.S_IREAD | stat.S_IWRITE | stat.S_IEXEC)
    funcao(alvo)


def apagar(caminho, tolerante=False):
    if not os.path.lexists(caminho):
        return
    opcao = dict(onexc=liberar) if sys.version_info >= (3, 12) else dict(onerror=liberar)
    try:
        shutil.rmtree(caminho, **opcao)
    except OSError:
        if not tolerante:
            raise


def pasta_temporaria(caso, prefixo):
    pasta = tempfile.mkdtemp(prefix=prefixo)
    caso.addCleanup(apagar, pasta)
    return pasta


def sem_o_time(ambiente):
    return {nome: valor for nome, valor in ambiente.items() if not nome.startswith("TIME_")}


def ambiente_isolado(caso):
    guardado = dict(os.environ)
    caso.addCleanup(lambda: (os.environ.clear(), os.environ.update(guardado)))
    for nome in [nome for nome in os.environ if nome.startswith(("CREW_", "TIME_"))]:
        del os.environ[nome]


def sem_manutencao_do_git(pasta):
    caminho = os.path.join(pasta, "gitconfig")
    with open(caminho, "w", encoding="utf-8") as f:
        f.write(SEM_MANUTENCAO)
    os.environ["GIT_CONFIG_GLOBAL"] = caminho


def vigiar_processos(caso):
    abertos, declarados = [], []
    original = subprocess.Popen.__init__

    def abrir(processo, *args, **kwargs):
        if hasattr(os, "killpg") and not kwargs.get("preexec_fn") and kwargs.get("process_group") is None:
            kwargs.setdefault("start_new_session", True)
        original(processo, *args, **kwargs)
        abertos.append(processo)

    patch = mock.patch.object(subprocess.Popen, "__init__", abrir)
    patch.start()
    caso.addCleanup(reprovar_soltos, caso, abertos, declarados)
    caso.addCleanup(patch.stop)
    return declarados.append


def grupo_vivo(grupo, prazo=0.2):
    if not hasattr(os, "killpg"):
        return False
    limite = time.monotonic() + prazo
    while True:
        try:
            os.killpg(grupo, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            pass
        if time.monotonic() >= limite:
            return True
        time.sleep(0.01)


def reprovar_soltos(caso, abertos, declarados):
    soltos = [p for p in abertos if p not in declarados and (p.returncode is None or grupo_vivo(p.pid))]
    for processo in soltos:
        if hasattr(os, "killpg"):
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(processo.pid, signal.SIGKILL)
        processo.kill()
        processo.wait()
    if soltos:
        comandos = "; ".join(repr(processo.args) for processo in soltos)
        caso.fail("processo em segundo plano sem declarar (espere o fim dele ou use self.declarar_fundo): " + comandos)


def sem_efeitos_de_fundo(crew):
    for nome in ("crew_recursos", "crew_gc"):
        fundo = crew.module(nome)
        fundo.disparar_original = fundo.disparar
        fundo.disparar = lambda: types.SimpleNamespace(poll=lambda: 0)
    triagem = crew.module("crew_triagem_pedido")
    triagem.conferir_original = triagem.conferir
    triagem.conferir = lambda a, nome, tipo: None
    crew.module("crew_main_vermelha").gh = lambda *args: "[]"
    crew.module("crew_autoatualiza").gh = lambda *args: (0, "[]")
    crew.module("crew_frentes").gh_api = lambda caminho: []
    prs = crew.module("crew_prs")
    prs.buscar_original = prs.buscar
    prs.buscar = lambda caminho: []
    mesa = crew.module("crew_mesa")
    mesa.executar_original = mesa.executar
    mesa.executar = lambda argv, ambiente: ""
