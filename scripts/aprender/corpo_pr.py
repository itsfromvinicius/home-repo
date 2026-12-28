from scripts.freios import registro_da_pr as registro
from scripts.freios import registro_texto as md

CAMPO = "**Atenção:** " + "ALTA"
TITULO = f"## {registro.SECAO_DA_PROVA}"
RISCO = "Merge Danger"
ROTULOS = ("**Door:** ", "**Blast Radius:** ", "**Atenção:** ", "**Categoria:** ")
SECOES = ("Summary", "Evidence", RISCO, registro.SECAO_DA_PROVA)
FORMA_DA_PROVA = f"{TITULO} não abre com a frase da prova e uma só linha Head: do commit atual"


class Invalido(ValueError):
    pass


def _secoes(linhas):
    titulos = [linha.crua for linha in linhas if linha.nivel in (1, 2)]
    if titulos != [f"## {nome}" for nome in SECOES]:
        raise Invalido("os títulos de nível 1 e 2 não são só os do modelo, na ordem")
    for nome in SECOES:
        if sum(1 for linha in linhas if linha.nivel and md.igual(linha.texto, nome)) != 1:
            raise Invalido(f"o título {nome} se repete num subtítulo")
        secao = md.trecho_da_secao(linhas, nome)
        if not any(linha.crua.strip() for linha in secao):
            raise Invalido(f"a seção {nome} está vazia")


def _prova(linhas, head):
    prova = [linha.crua for linha in md.trecho_da_secao(linhas, registro.SECAO_DA_PROVA) if linha.vale and linha.texto]
    if len(prova) < 2 or prova[1] != f"Head: {head}":
        raise Invalido(FORMA_DA_PROVA)
    if prova[0] not in (registro.FRASE, "BLOQUEADA-parcial"):
        raise Invalido(FORMA_DA_PROVA)
    if md.valores_de(prova, "Head") != [head] or prova.count(registro.FRASE) + prova.count("BLOQUEADA-parcial") != 1:
        raise Invalido(FORMA_DA_PROVA)


def _risco(linhas):
    secao = [linha for linha in md.trecho_da_secao(linhas, RISCO) if linha.vale and linha.texto]
    campos = [linha for linha in secao if linha.crua.startswith(ROTULOS)]
    if len(campos) != len(ROTULOS) or not all(c.crua.startswith(r) for c, r in zip(campos, ROTULOS)):
        raise Invalido("Door, Blast Radius, Atenção e Categoria não aparecem uma vez cada, em negrito e nesta ordem")
    porta, alcance, campo, categoria = campos
    if porta.crua not in ("**Door:** one-way", "**Door:** two-way") or campo.crua != CAMPO:
        raise Invalido("Door não é one-way nem two-way, ou a atenção não é só ALTA")
    if not md.valores_de([alcance.texto], "Blast Radius"):
        raise Invalido("Blast Radius está sem texto")
    if registro.falta_da_issue(secao[secao.index(categoria) + 1 :], "itsfromvinicius/home-repo"):
        raise Invalido("depois da Categoria falta Sem issue ou Closes com a URL completa")


def metadados(corpo, head):
    linhas = md.linhas_do_corpo(corpo)
    _secoes(linhas)
    _prova(linhas, head)
    _risco(linhas)
    textos = [linha.texto for linha in linhas if linha.vale]
    if md.valores_de(textos, "Atenção") != ["ALTA"] or registro.falta_da_categoria(textos, registro.ler_categorias()):
        raise Invalido("há outra linha de atenção, ou a categoria não está na lista")
    originais = corpo.split("\n")
    if originais.count(CAMPO) != 1 or originais.count(TITULO) != 1:
        raise Invalido(f"a linha {CAMPO} ou {TITULO} se repete")
    return {originais.index(CAMPO) + 1, originais.index(TITULO) + 1}
