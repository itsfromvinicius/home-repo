import math
import multiprocessing
import sys
from dataclasses import replace
from multiprocessing.connection import wait
from pathlib import Path

from scripts.mutar import diff

COPIAS_POR_ARQUIVO = 2


class CopiaSuja(Exception):
    pass


class PrecisaFicarSozinho(Exception):
    pass


def falhou_acompanhado(dados):
    if dados.get("acompanhado"):
        raise PrecisaFicarSozinho


def cota(livres, peso, resto):
    parte = max(COPIAS_POR_ARQUIVO, math.ceil(livres * peso / resto))
    return livres if livres - parte < COPIAS_POR_ARQUIVO else parte


def _peso(item):
    return sum(fim - inicio + 1 for inicio, fim in item["linhas"])


def _trabalhar(canal, trabalho, item, copias):
    canal.send(trabalho(item, copias))
    canal.close()


def _abrir(contexto, trabalho, item, grupo):
    leitura, escrita = contexto.Pipe(duplex=False)
    sys.stdout.flush()
    processo = contexto.Process(target=_trabalhar, args=(escrita, trabalho, item, grupo))
    processo.start()
    escrita.close()
    return leitura, processo


def repartir(itens, copias, trabalho, parar):
    contexto = multiprocessing.get_context("fork")
    livres = list(copias)
    fila = sorted(enumerate(itens), key=lambda par: -_peso(par[1]))
    ativos, feitos = {}, {}
    while ativos or fila:
        while fila and len(livres) >= COPIAS_POR_ARQUIVO:
            quantas = cota(len(livres), _peso(fila[0][1]), sum(_peso(item) for _, item in fila))
            grupo, livres = tuple(livres[:quantas]), livres[quantas:]
            numero, item = fila.pop(0)
            leitura, processo = _abrir(contexto, trabalho, item, grupo)
            ativos[leitura] = numero, processo, grupo
        for leitura in wait(list(ativos)):
            numero, processo, grupo = ativos.pop(leitura)
            try:
                feitos[numero] = leitura.recv()
            except EOFError:
                feitos[numero] = None
            processo.join()
            livres += grupo
            if parar(feitos[numero]):
                fila = []
    return [(itens[numero], feitos[numero]) for numero in sorted(feitos)]


def _isolado(rodada, um_arquivo):
    def trabalho(item, copias):
        parte = {"arquivos": [item], "mutantes": [], "problemas": [], "avisos": [], "suja": None, "acompanhado": True}
        try:
            um_arquivo(replace(rodada, copias=copias), item, parte)
        except PrecisaFicarSozinho:
            parte["sozinho"] = True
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
    if len(de_python) > 1 and len(rodada.copias) >= 2 * COPIAS_POR_ARQUIVO:
        trabalho = _isolado(rodada, um_arquivo)
        sujas, sozinhos = [], []
        for item, parte in repartir(de_python, rodada.copias, trabalho, lambda p: bool(p and p["suja"])):
            if parte and parte.get("sozinho"):
                sozinhos.append(item)
            else:
                _somar(dados, item, parte, sujas)
        if sujas:
            raise CopiaSuja("; ".join(sujas))
        itens = [i for i in itens if i in sozinhos or i not in de_python]
    for item in itens:
        um_arquivo(rodada, item, dados)
