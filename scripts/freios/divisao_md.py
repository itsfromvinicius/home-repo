import re
from collections import Counter

from scripts.freios.divisao_python import Bloco, cortar, trecho

TITULO = re.compile(r"(#{1,6})[ \t]+(.*?)[ \t#]*$")
CERCA = re.compile(r"[ ]{0,3}(`{3,}|~{3,})")
ANCORA = re.compile(r"\]\(#([^)\s]+)\)")


def titulos(linhas):
    achados = []
    cerca = None
    frente = bool(linhas) and linhas[0].strip() == "---"
    for numero, linha in enumerate(linhas):
        if frente:
            frente = numero == 0 or linha.strip() != "---"
            continue
        marca = CERCA.match(linha)
        if marca and (cerca is None or marca.group(1).startswith(cerca)):
            cerca = marca.group(1) if cerca is None else None
        achado = TITULO.match(linha)
        if achado and cerca is None and not marca:
            achados.append((numero, len(achado.group(1)), achado.group(2)))
    return achados


def _ancora(titulo):
    return re.sub(r"[^\w\- ]", "", titulo.lower()).replace(" ", "-")


def _cortes(achados, nivel, total):
    cortes = [(0, "")]
    for numero, atual, titulo in achados:
        nome = titulo if atual == nivel else ""
        if atual <= nivel and (nome or cortes[-1][1]):
            cortes.append((numero, nome))
    return [(a, b, nome) for (a, nome), (b, _) in zip(cortes, cortes[1:] + [(total, "")])]


def _paragrafos(linhas, primeira, depois):
    inicios = [n for n in range(primeira + 1, depois) if linhas[n].strip() and not linhas[n - 1].strip()]
    return [(n, f"linhas {n + 1}-{m}") for n, m in zip(inicios, inicios[1:] + [depois])]


def _partes(dados, linhas, achados, corte):
    primeira, depois, _ = corte
    marcas = [(n, titulo) for n, _, titulo in achados if primeira < n < depois] or _paragrafos(linhas, primeira, depois)
    posicoes = cortar(dados)
    fins = [n for n, _ in marcas[1:]] + [depois]
    return tuple((nome, trecho(dados, posicoes, n, fim)["tokens"]) for (n, nome), fim in zip(marcas, fins))


def blocos(dados):
    linhas = [linha.decode("utf-8", errors="replace").rstrip("\r\n") for linha in dados.splitlines(keepends=True)]
    achados = titulos(linhas)
    repetidos = [nivel for nivel, vezes in Counter(nivel for _, nivel, _ in achados).items() if vezes > 1]
    cortes = _cortes(achados, min(repetidos), len(linhas)) if repetidos else [(0, len(linhas), "")]
    donos = {}
    for i, (primeira, depois, nome) in enumerate(cortes):
        donos.update({_ancora(titulo): i for n, _, titulo in achados if nome and primeira <= n < depois})
    posicoes = cortar(dados)
    saida = []
    for i, corte in enumerate(cortes):
        primeira, depois, nome = corte
        links = ANCORA.findall("\n".join(linhas[primeira:depois]))
        saida.append(Bloco(
            nome, **trecho(dados, posicoes, primeira, depois), fica=not nome,
            afim=frozenset(donos[a] for a in links if donos.get(a, i) != i) if nome else frozenset(),
            partes=_partes(dados, linhas, achados, corte) if nome else (), indice=i,
        ))
    return saida
