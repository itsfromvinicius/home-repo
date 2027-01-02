import multiprocessing
import sys
from dataclasses import replace
from multiprocessing.connection import wait
from pathlib import Path

from scripts.mutar import diff


class CopiaSuja(Exception):
    pass


def _trabalhar(canal, trabalho, item, copias):
    canal.send(trabalho(item, copias))
    canal.close()


def repartir(itens, copias, trabalho, parar):
    contexto = multiprocessing.get_context("fork")
    quantos = min(len(itens), len(copias))
    livres = [copias[n::quantos] for n in range(quantos)]
    fila, ativos, feitos = list(enumerate(itens)), {}, {}
    while ativos or fila:
        while fila and livres:
            numero, item = fila.pop(0)
            leitura, escrita = contexto.Pipe(duplex=False)
            grupo = livres.pop(0)
            sys.stdout.flush()
            processo = contexto.Process(target=_trabalhar, args=(escrita, trabalho, item, grupo))
            processo.start()
            escrita.close()
            ativos[leitura] = numero, processo, grupo
        for leitura in wait(list(ativos)):
            numero, processo, grupo = ativos.pop(leitura)
            try:
                feitos[numero] = leitura.recv()
            except EOFError:
                feitos[numero] = None
            processo.join()
            livres.append(grupo)
            if parar(feitos[numero]):
                fila = []
    return [(itens[numero], feitos[numero]) for numero in sorted(feitos)]


def _isolado(rodada, um_arquivo):
    def trabalho(item, copias):
        parte = {"arquivos": [item], "mutantes": [], "problemas": [], "avisos": [], "suja": None}
        try:
            um_arquivo(replace(rodada, copias=copias), item, parte)
        except CopiaSuja as erro:
            parte["suja"] = str(erro)
        return parte

    return trabalho


def _somar(dados, item, parte, sujas):
    if parte is None:
        dados["problemas"].append(f"o processo que media {item['arquivo']} morreu sem devolver o resultado")
        return
    item.update(parte["arquivos"][0])
    for chave in ("mutantes", "problemas", "avisos"):
        dados[chave] += parte[chave]
    if parte["suja"]:
        sujas.append(parte["suja"])


def medir(rodada, itens, dados, um_arquivo):
    de_python = [i for i in itens if Path(i["arquivo"]).suffix in diff.PYTHON]
    if min(len(de_python), len(rodada.copias)) > 1:
        trabalho = _isolado(rodada, um_arquivo)
        sujas = []
        for item, parte in repartir(de_python, rodada.copias, trabalho, lambda p: bool(p and p["suja"])):
            _somar(dados, item, parte, sujas)
        if sujas:
            raise CopiaSuja("; ".join(sujas))
        itens = [i for i in itens if i not in de_python]
    for item in itens:
        um_arquivo(rodada, item, dados)
