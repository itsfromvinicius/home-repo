from contextlib import contextmanager
from contextvars import ContextVar

from scripts.coletor import guarda
from scripts.posts_x import barra, fila
from scripts.posts_x.caminho import NaoPublicou

_RESERVA = ContextVar("reserva_da_saida", default=None)


class Mudou(NaoPublicou):
    pass


@contextmanager
def sem_tela(rodada, post, tentativa=None):
    if rodada.trava is None:
        yield
        return
    if not tentativa:
        rodada.gravar()
    indice = len(rodada.estado["registro"]) - 1
    rodada.trava.close()
    token = _RESERVA.set((rodada, post) if tentativa else None)
    try:
        yield
    finally:
        _RESERVA.reset(token)
        rodada.trava.enter_context(guarda.tranca(rodada.pasta))
        estado = fila.ler(rodada.pasta)
        atual = fila.achar(estado, post["id"])
        if atual != post:
            raise RuntimeError("a reserva de envio mudou durante a chamada")
        estado["posts"][estado["posts"].index(atual)] = post
        if tentativa:
            if estado["registro"][indice] != tentativa:
                raise RuntimeError("o registro da tentativa mudou durante a chamada")
            estado["registro"][indice] = tentativa
        rodada.estado = estado


def conferir(rodada, post):
    if fila.em_duvida(rodada.pasta, rodada.estado):
        raise Mudou("há outro post em dúvida")
    if fila.selo_do_post(post, post["partes"], rodada.pasta) != post.get("selo"):
        raise Mudou("o texto ou o anexo não é o que foi aprovado")
    motivo = rodada.mudou_depois_do_sim(post)
    if motivo:
        raise Mudou(motivo)


@contextmanager
def reserva(rodada, post):
    try:
        with barra.conferir(rodada.pasta):
            conferir(rodada, post)
            yield
    except (OSError, ValueError) as erro:
        raise Mudou("não consegui conferir as anotações da barra") from erro


def antes_de_sair():
    if not (dados := _RESERVA.get()):
        return
    rodada, post = dados
    with guarda.tranca(rodada.pasta):
        rodada.estado = fila.ler(rodada.pasta)
        if fila.achar(rodada.estado, post["id"]) != post:
            raise Mudou("a reserva não é mais a mesma")
        with reserva(rodada, post):
            if motivo := rodada.interrompido(post):
                raise NaoPublicou(motivo)
            rodada.gravar()
