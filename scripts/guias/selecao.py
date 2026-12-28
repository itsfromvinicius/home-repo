import posixpath
from collections import defaultdict

from scripts.guias import citacoes
from scripts.guias.arvore import Arvore, Falha, comparar, mudancas
from scripts.guias.comandos import comandos

GUIAS = ".agents/skills/verify-video"
VIDEO = "scripts/video/"


def _teste(caminho):
    nome = posixpath.basename(caminho)
    return nome.startswith("test_") or ".test." in nome or "/dados_de_teste/" in caminho


def _superficie(caminho, entradas):
    if not caminho.startswith(VIDEO) or _teste(caminho):
        return False
    return caminho in entradas or caminho.endswith((".html", "/__main__.py"))


def _resposta(mudanca, citadas, entradas):
    estado, novo, antigo = mudanca
    caminhos = [c for c in (novo, antigo) if c]
    if any(c in citadas.por_arquivo for c in caminhos):
        return "conferir"
    if all(not c.startswith(VIDEO) or _teste(c) for c in caminhos):
        return "nada"
    duvida = estado != "A" and novo in citadas.ambiguos
    if estado != "D" and not duvida and _superficie(novo, entradas):
        return "superficie_sem_guia"
    return "cobertura_desconhecida"


def _motivos(achadas):
    linhas = defaultdict(set)
    for guia, linha, motivo in achadas:
        linhas[(guia, motivo)].add(linha)
    return [{"guia": guia, "linhas": sorted(ns), "motivo": motivo} for (guia, motivo), ns in sorted(linhas.items())]


def _item(mudanca, citadas):
    _, novo, antigo = mudanca
    item = {"arquivo": novo}
    if antigo:
        item["antes"] = antigo
    achadas = citadas.por_arquivo.get(novo, set()) | citadas.por_arquivo.get(antigo, set())
    if achadas:
        item["guias"] = _motivos(achadas)
    return item


def _resultado(saida):
    if saida["conferir"]:
        return "há guias a conferir"
    if saida["superficie_sem_guia"] or saida["cobertura_desconhecida"]:
        return "cobertura desconhecida"
    return "nada a revisar"


def selecionar(raiz, base, cabeca="HEAD", pasta=GUIAS):
    antes, cabeca = comparar(raiz, base, cabeca)
    arvores = [(arvore, comandos(arvore)) for arvore in (Arvore(raiz, antes), Arvore(raiz, cabeca))]
    atuais = arvores[-1][1]
    if not atuais:
        raise Falha("não achei os comandos em scripts/video/cli.py")
    guias, citadas = citacoes.ler(arvores, pasta.rstrip("/"))
    if not guias:
        raise Falha("não achei nenhum guia na pasta de --guias")
    entradas = set().union(*atuais.values())
    saida = {"conferir": [], "superficie_sem_guia": [], "cobertura_desconhecida": [], "nada": []}
    for mudanca in mudancas(raiz, antes, cabeca):
        saida[_resposta(mudanca, citadas, entradas)].append(_item(mudanca, citadas))
    return {
        "resultado": _resultado(saida),
        **saida,
        "nao_verificadas": sorted(set(atuais) - citadas.comandos),
        "caminhos_externos": len(citadas.externos),
    }
