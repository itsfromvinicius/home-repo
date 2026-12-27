import contextlib
import os
import time

Fail = None
crew = None

ESPERA_DA_TRAVA_SEGUNDOS = 1
SONDAGENS = 5


def arquivo(nome, passo):
    return os.path.join(crew.STATE, nome, passo + ".lock")


def ocupado(nome, passo):
    caminho = arquivo(nome, passo)
    if not os.path.exists(caminho):
        return False
    with open(caminho, "a+b") as trava:
        for _ in range(SONDAGENS):
            if crew.module("crew_fila").tentar_travar(trava):
                return False
            time.sleep(0.02)
    return True


@contextlib.contextmanager
def trancado(nome, passo):
    limite = time.monotonic() + ESPERA_DA_TRAVA_SEGUNDOS
    with open(arquivo(nome, passo), "a+b") as trava:
        while not (minha := crew.module("crew_fila").tentar_travar(trava)) and time.monotonic() < limite:
            time.sleep(0.05)
        yield minha


def fechado(nome):
    return bool(crew.file_state(crew.meta_path(nome)).get("closed")) or ocupado(nome, "close")


def em_troca(nome):
    return fechado(nome) or ocupado(nome, "retomar")


def meta_trancado(nome):
    return crew.module("crew_fila").trancar(crew.meta_path(nome), "meta", "o meta.json de %s está trancado" % nome)


def anotar(meta, **novo):
    with meta_trancado(meta["name"]):
        if fechado(meta["name"]):
            return False
        meta.update(novo)
        crew.write_meta(meta)
    return True


def anotar_painel(meta, pane):
    return anotar(meta, pane=pane)


def recusar_de_novo(a, meta):
    avisos = [] if a.force else crew.module("crew_destino").recusar_com_trabalho(meta)
    if getattr(a, "sozinho", None):
        crew.module("crew_fecha_sozinho").recusar(meta)
    return avisos


def conferir_abertura(meta, abertura):
    if meta.get("closed") or meta.get("started") != abertura:
        raise Fail("close", "a tentativa já fechou ou mudou de abertura")


def gravar_fechamento(meta, abertura, mesclada):
    nome = meta["name"]
    conferir_abertura(crew.read_meta(nome), abertura)
    perguntas = crew.module("crew_conversa").pendentes_do_chief(nome, abertura) if mesclada else set()
    crew.write_meta(meta)
    if perguntas:
        crew.module("crew_conversa").fechar_perguntas(nome, perguntas, abertura)


def derrubar(a, abertura=None, mesclada=False):
    nome = a.name
    with trancado(nome, "close") as minha:
        if not minha:
            raise Fail("close", "o worker %s já está sendo fechado por outro processo" % nome)
        with meta_trancado(nome):
            meta = crew.read_meta(nome)
            conferir_abertura(meta, abertura)
            conferir_abertura(meta, getattr(a, "abertura", abertura))
        avisos = recusar_de_novo(a, meta)
        vinculos = crew.module("crew_vinculo")
        with crew.module("crew_decisoes").trancado() if mesclada else contextlib.nullcontext():
            with meta_trancado(nome):
                conferir_abertura(crew.read_meta(nome), abertura)
            notas = crew.take_down(meta, a.force) + avisos
            meta["closed"] = crew.now("auto")
            with meta_trancado(nome):
                registro = vinculos.capturar(meta, notas)
                gravar_fechamento(meta, abertura, mesclada)
        vinculos.salvar(registro, notas)
    return meta, notas
