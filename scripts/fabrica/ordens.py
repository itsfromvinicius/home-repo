import contextlib
import functools
import io
import json
import os
import re
import sys
from typing import NamedTuple
from unittest import mock

from scripts.fabrica import depois_das_revisoes, entrada, mundo_da_pr as m, paradas, passo
from scripts.freios import registro_da_pr, registro_texto

TAMANHO = 3
FORA = (
    "corrida entre ler e gravar; auto-merge armado que o GitHub executa antes do aviso; prova feita pela própria "
    "revisão da Fábrica; conserto do vermelho e adiamento da prova com card completo; rascunho, fork, autor sem "
    "escrita e outra base; Door: one-way; várias PRs; teto diário e reposição por idade; sino e gatilhos do YAML; "
    "espera do CLEAN depois de uma junção pura; entrega do dono, cartão e categorias da PR; regra dos achados por "
    "data; link simbólico; sequência maior que o tamanho pedido (4 leva minutos)"
)
HORA = re.compile(r"\d{4}-\d\d-\d\dT[\d:.]+(?:Z|\+00:00)")
PARADO = ("agent:blocked", "needs-a-human")
ARMADA = {
    "comum": ("conflito", "revisão limpa", "verdes"),
    "grave": ("conflito", "prova", "revisão limpa", "verdes"),
    "trava": ("conflito", "prova", "sim do dono", "revisão limpa", "verdes"),
}
SAIDA = ("liberar", "commit", "verdes", "prova", "revisor de fora", "sim do dono", "liberar", "repetir")


class Quebra(NamedTuple):
    motivo: str
    sequencia: tuple

    def __str__(self):
        return f"{self.motivo}: {' → '.join(self.sequencia)}"


def avisar(mundo, acao):
    return ["acao", acao, m.head(mundo)]


def fim_do_fluxo(mundo, fluxo, conclusao):
    return ["fluxo", fluxo, m.head(mundo), conclusao]


def commit(api, mundo, puro=False):
    mundo["puros"].append(puro)
    mundo["checks"] = None
    mundo["conflito"] = False
    for nome in ("agent:implement", "agent:review"):
        api.etiquetar(nome, False)
    return avisar(mundo, "synchronize")


def revisao(api, mundo, tipo):
    indice = len(mundo["puros"]) - 1
    mundo["registros"].append([indice, tipo])
    if tipo in ("limpa", "achado", "pessoa"):
        mundo["rodadas"].append(["agent-review.yml", indice, "success"])
        api.etiquetar("agent:review", False)
    return fim_do_fluxo(mundo, "agent-review.yml", "success")


def checks(api, mundo, conclusao):
    mundo["checks"] = conclusao
    return fim_do_fluxo(mundo, "freios.yml", conclusao)


def sim(api, mundo):
    mundo["registros"].append([len(mundo["puros"]) - 1, "sim"])
    return avisar(mundo, "labeled")


def prova(api, mundo):
    mundo["prova"] = len(mundo["puros"]) - 1
    return avisar(mundo, "edited")


def liberar(api, mundo):
    for nome in list(mundo["etiquetas"]):
        api.etiquetar(nome, False)
    return avisar(mundo, "retomar")


def bloquear(api, mundo):
    api.etiquetar("agent:blocked", True)
    return avisar(mundo, "labeled")


def conflito(api, mundo):
    mundo["conflito"] = not mundo["conflito"]
    return avisar(mundo, "agenda")


def execucao_ruim(api, mundo, conclusao):
    mundo["rodadas"].append(["agent-review.yml", len(mundo["puros"]) - 1, conclusao])
    return fim_do_fluxo(mundo, "agent-review.yml", conclusao)


def repetir(api, mundo):
    return avisar(mundo, "agenda")


def evento_velho(api, mundo):
    return ["fluxo", "agent-review.yml", m.sha(len(mundo["puros"]) - 2), "failure"]


EVENTOS = {
    "commit": commit,
    "junção pura da main": lambda api, mundo: commit(api, mundo, True),
    "revisão limpa": lambda api, mundo: revisao(api, mundo, "limpa"),
    "revisão com achado": lambda api, mundo: revisao(api, mundo, "achado"),
    "revisão pede pessoa": lambda api, mundo: revisao(api, mundo, "pessoa"),
    "revisor de fora": lambda api, mundo: revisao(api, mundo, "fora"),
    "verdes": lambda api, mundo: checks(api, mundo, "success"),
    "check vermelho": lambda api, mundo: checks(api, mundo, "failure"),
    "check cancelado": lambda api, mundo: checks(api, mundo, "cancelled"),
    "sim do dono": sim,
    "prova": prova,
    "liberar": liberar,
    "bloquear": bloquear,
    "conflito": conflito,
    "execução cancelada": lambda api, mundo: execucao_ruim(api, mundo, "cancelled"),
    "execução falhou": lambda api, mundo: execucao_ruim(api, mundo, "failure"),
    "repetir": repetir,
    "evento velho": evento_velho,
}


def acordar(api, aviso):
    try:
        if aviso[0] == "fluxo":
            _, fluxo, alvo, conclusao = aviso
            passo.continuar(api, m.RAMO, fluxo, {"HEAD_SHA": alvo, "CONCLUSAO": conclusao})
        else:
            passo.automatico(api, m.NUMERO, aviso[1], aviso[2])
    except SystemExit as recusa:
        if not str(recusa).startswith("o gh recusou"):
            raise


def acontecer(mundo, nome):
    api = m.Api(mundo)
    aviso = EVENTOS[nome](api, mundo)
    with mock.patch.object(passo, "exigir", api.gh):
        acordar(api, aviso)
    if mundo["armada"]:
        mundo["quebra"] = mundo["quebra"] or m.falta_para_entrar(mundo)


def guardada(ler):
    lidas = functools.cache(lambda texto: tuple(ler(texto)))
    return lambda texto: list(lidas(texto))


@contextlib.contextmanager
def isolado():
    def junta(mundo_head):
        return int(mundo_head[0], 16) - 1

    atual = {}

    def antes_da_juncao(_, head):
        indice = junta(head)
        return m.sha(indice - 1) if indice and atual["mundo"]["puros"][indice] else None

    def registrar_depois(_, dados, *__):
        atual["mundo"]["registros"].append([junta(dados["head"]), "limpa"])
        return True

    trocas = [
        mock.patch.dict(os.environ, {}, clear=True),
        mock.patch.object(depois_das_revisoes, "publicar", registrar_depois),
        mock.patch.object(entrada, "permissao_por_id", return_value="write"),
        mock.patch("scripts.freios.sim_herdado.buscar"),
        mock.patch("scripts.freios.sim_herdado.antes_da_juncao", antes_da_juncao),
        mock.patch.object(passo, "merge_puro", return_value=False),
        mock.patch("scripts.freios.achados.regra_desde", return_value=""),
        mock.patch.object(registro_da_pr, "entrada_na_base", return_value=""),
        mock.patch.object(registro_da_pr, "faltas_da_entrega", return_value=[]),
        mock.patch.object(registro_texto, "sem_caixa_nem_acento", functools.cache(registro_texto.sem_caixa_nem_acento)),
        mock.patch.object(registro_texto, "linhas_do_corpo", guardada(registro_texto.linhas_do_corpo)),
        contextlib.redirect_stdout(io.StringIO()),
    ]
    with contextlib.ExitStack() as pilha:
        for troca in trocas:
            pilha.enter_context(troca)
        yield atual


def copia(mundo):
    return json.loads(json.dumps(mundo))


def chave(mundo):
    marcas = [(um["event"], um["label"]["name"]) for um in mundo["eventos"]]
    recentes = list(dict.fromkeys(reversed(marcas)))
    return HORA.sub("", json.dumps(dict(mundo, eventos=recentes), sort_keys=True))


def parada(mundo):
    anunciada = any(um["body"].startswith(paradas.MARCA) for um in mundo["comentarios"])
    return not mundo["mesclada"] and (anunciada or any(nome in mundo["etiquetas"] for nome in PARADO))


def sem_saida(mundo, atual):
    tentativa = atual["mundo"] = copia(mundo)
    for nome in SAIDA:
        if not tentativa["mesclada"]:
            acontecer(tentativa, nome)
    return None if tentativa["mesclada"] else "parada sem saída"


def vizinhos(mundo, atual):
    for nome in EVENTOS:
        seguinte = atual["mundo"] = copia(mundo)
        acontecer(seguinte, nome)
        yield nome, seguinte


def novidades(fronteira, vistos, atual):
    for mundo, caminho in fronteira:
        for nome, depois in vizinhos(mundo, atual):
            marca = chave(depois)
            if marca not in vistos:
                vistos.add(marca)
                yield depois, (*caminho, nome)


def um_nivel(fronteira, vistos, atual):
    seguinte = []
    for depois, caminho in novidades(fronteira, vistos, atual):
        if motivo := depois["quebra"] or (parada(depois) and sem_saida(depois, atual)):
            return Quebra(motivo, caminho), []
        if not depois["mesclada"]:
            seguinte.append((depois, caminho))
    return None, seguinte


def ja_vivida(perfil, inicio, atual):
    mundo = atual["mundo"] = m.novo(perfil)
    for nome in inicio:
        acontecer(mundo, nome)
    return mundo


def explorar_de(mundo, inicio, tamanho, atual):
    if mundo["quebra"]:
        return Quebra(mundo["quebra"], inicio)
    fronteira, vistos = [(mundo, inicio)], {chave(mundo)}
    for _ in range(tamanho):
        quebra, fronteira = um_nivel(fronteira, vistos, atual)
        if quebra:
            return quebra
    return None


def explorar(perfil, tamanho=TAMANHO):
    with isolado() as atual:
        for inicio in ((), ARMADA[perfil]):
            if quebra := explorar_de(ja_vivida(perfil, inicio, atual), inicio, tamanho, atual):
                return quebra
    return None


def main(argumentos):
    tamanho = int(argumentos[0]) if argumentos else TAMANHO
    quebras = 0
    for perfil in m.PERFIS:
        quebra = explorar(perfil, tamanho)
        quebras += bool(quebra)
        print(f"{perfil}, até {tamanho} acontecimentos: {quebra or 'nenhuma propriedade quebrada'}")
    print(f"O modelo não cobre: {FORA}.")
    return 1 if quebras else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
