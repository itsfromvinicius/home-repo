import posixpath
from collections import defaultdict

from scripts.guias import citacoes, dependencias
from scripts.guias.arvore import Arvore, Falha, comparar, mudancas
from scripts.guias.comandos import CLI, comandos

GUIAS = ".agents/skills/verify-video"
VIDEO = "scripts/video/"


def _teste(caminho):
    nome = posixpath.basename(caminho)
    return nome.startswith("test_") or ".test." in nome or "/dados_de_teste/" in caminho


def _superficie(caminho, entradas):
    if not caminho.startswith(VIDEO) or _teste(caminho):
        return False
    return caminho in entradas or caminho.endswith((".html", "/__main__.py"))


def _resposta(mudanca, citadas, entradas, importados):
    estado, novo, antigo = mudanca
    caminhos = [c for c in (novo, antigo) if c]
    if any(c in importados for c in caminhos):
        return "cobertura_desconhecida"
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


def _item(mudanca, citadas, guias, novos):
    _, novo, antigo = mudanca
    item = {"arquivo": novo}
    if antigo:
        item["antes"] = antigo
    achadas = citadas.por_arquivo.get(novo, set()) | citadas.por_arquivo.get(antigo, set())
    if achadas:
        item["guias"] = _motivos(achadas)
    for guia in (novo, antigo):
        if guia in guias:
            item.setdefault("guias", []).append({"guia": guia, "linhas": [], "motivo": "é o próprio guia"})
            break
    if novo == CLI and novos:
        item["comandos_novos"] = novos
    return item


def _resultado(saida):
    if saida["conferir"]:
        return "há guias a conferir"
    if saida["superficie_sem_guia"] or saida["cobertura_desconhecida"]:
        return "cobertura desconhecida"
    return "nada a revisar"


def _importados(raiz, arvores, diff):
    externos = {c for _, *nomes in diff for c in nomes if c and c.endswith(".py") and not c.startswith(VIDEO)}
    if not externos:
        return set()
    fontes = {
        (c, sha)
        for arvore, _ in arvores
        for c, sha in arvore.arquivos.items()
        if c.startswith(VIDEO) and c.endswith(".py") and not _teste(c)
    }
    return dependencias.usadas(raiz, fontes, externos)


def selecionar(raiz, base, cabeca="HEAD", pasta=GUIAS):
    antes, cabeca = comparar(raiz, base, cabeca)
    arvores = [(arvore, comandos(arvore)) for arvore in (Arvore(raiz, antes), Arvore(raiz, cabeca))]
    atuais = arvores[-1][1]
    if not atuais:
        raise Falha("não achei os comandos em scripts/video/cli.py")
    pasta = pasta.rstrip("/")
    guias, citadas = citacoes.ler(arvores, pasta)
    if not guias:
        raise Falha("não achei nenhum guia na pasta de --guias")
    anteriores = arvores[0][0]
    guias = set(guias) | {c for c in anteriores.arquivos if c.startswith(pasta + "/") and c.endswith(".md")}
    novos = sorted(atuais.keys() - arvores[0][1].keys() - citadas.comandos)
    entradas = set().union(*atuais.values())
    diff = list(mudancas(raiz, antes, cabeca))
    importados = _importados(raiz, arvores, diff)
    saida = {"conferir": [], "superficie_sem_guia": [], "cobertura_desconhecida": [], "nada": []}
    for mudanca in diff:
        item = _item(mudanca, citadas, guias, novos)
        if "guias" in item:
            grupo = "conferir"
        elif "comandos_novos" in item:
            grupo = "superficie_sem_guia"
        else:
            grupo = _resposta(mudanca, citadas, entradas, importados)
        saida[grupo].append(item)
    return {
        "resultado": _resultado(saida),
        **saida,
        "nao_verificadas": sorted(set(atuais) - citadas.comandos),
        "caminhos_externos": len(citadas.externos),
    }
