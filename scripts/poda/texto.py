import re

CERCA = re.compile(r"^\s*(```+|~~~+)")
SEPARADOR_DE_TABELA = re.compile(r"^\s*\|?[\s:|-]*-{3,}[\s:|-]*$")
MARCA_DE_LISTA = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+")
LETRAS_MINIMAS = 30


def linhas_de_prosa(texto):
    cerca = ""
    for numero, linha in enumerate(texto.splitlines(), 1):
        marca = CERCA.match(linha)
        if cerca:
            if marca and marca[1].startswith(cerca):
                cerca = ""
        elif marca:
            cerca = marca[1]
        else:
            yield numero, linha


def linhas_de_conteudo(texto):
    for numero, linha in enumerate(texto.splitlines(), 1):
        frase = " ".join(MARCA_DE_LISTA.sub("", linha).split())
        if frase and not SEPARADOR_DE_TABELA.match(linha):
            yield numero, frase


def afirmacoes(texto):
    linhas = list(linhas_de_prosa(texto))
    for indice, (numero, linha) in enumerate(linhas):
        seguinte = linhas[indice + 1][1] if indice + 1 < len(linhas) else ""
        cabecalho_de_tabela = "|" in linha and SEPARADOR_DE_TABELA.match(seguinte)
        if linha.lstrip().startswith("#") or cabecalho_de_tabela or SEPARADOR_DE_TABELA.match(linha):
            continue
        frase = " ".join(MARCA_DE_LISTA.sub("", linha).split())
        if sum(c.isalpha() for c in frase) >= LETRAS_MINIMAS:
            yield numero, frase
