from scripts.freios import registro_da_pr as registro
from scripts.freios import registro_texto as md

CAMPO = "**Atenção:** " + "ALTA"
CARTAO = "Para decidir"
CAMPO_NO_CARTAO = f"- {CAMPO}"
TITULO = f"## {registro.SECAO_DA_PROVA}"
RISCO = "Merge Danger"
ROTULOS = ("**Door:** ", "**Blast Radius:** ", "**Atenção:** ", "**Categoria:** ")
SECOES = ("Summary", "Evidence", RISCO, registro.SECAO_DA_PROVA)


class Invalido(ValueError):
    pass


def _tem_cartao(linhas):
    titulos = [linha.crua for linha in linhas if linha.nivel in (1, 2)]
    return titulos[:1] == [f"## {CARTAO}"]


def _secoes(linhas, nomes):
    titulos = [linha.crua for linha in linhas if linha.nivel in (1, 2)]
    if titulos != [f"## {nome}" for nome in nomes]:
        raise Invalido("os títulos de nível 1 e 2 não são só os do modelo, na ordem")
    for nome in nomes:
        if sum(1 for linha in linhas if linha.nivel and md.igual(linha.texto, nome)) != 1:
            raise Invalido(f"o título {nome} se repete num subtítulo")
        secao = md.trecho_da_secao(linhas, nome)
        if not any(linha.crua.strip() for linha in secao):
            raise Invalido(f"a seção {nome} está vazia")


def _prova(linhas, corpo, head):
    prova = registro.linhas_da_prova(md.trecho_da_secao(linhas, registro.SECAO_DA_PROVA))
    abertura = next(filter(None, prova), "")
    if registro.marca_de_prova_parcial(abertura):
        falta = md.falta_do_head(prova, head, f'a seção "{registro.SECAO_DA_PROVA}"')
    else:
        falta = registro.falta_da_prova(corpo, head)
    if falta:
        raise Invalido(falta)


def _campos_do_risco(linhas, rotulos):
    secao = [linha for linha in md.trecho_da_secao(linhas, RISCO) if linha.vale and linha.texto]
    campos = [linha for linha in secao if linha.crua.startswith(rotulos)]
    if len(campos) != len(rotulos) or not all(c.crua.startswith(r) for c, r in zip(campos, rotulos)):
        raise Invalido(f"{RISCO} não traz uma vez cada, em negrito e nesta ordem: {' '.join(rotulos)}")
    if registro.falta_da_issue(secao[secao.index(campos[-1]) + 1 :], "itsfromvinicius/home-repo"):
        raise Invalido("depois da Categoria falta Sem issue ou Closes com a URL completa")
    return campos


def _risco_sem_cartao(linhas):
    porta, alcance, campo, _ = _campos_do_risco(linhas, ROTULOS)
    if porta.crua not in ("**Door:** one-way", "**Door:** two-way") or campo.crua != CAMPO:
        raise Invalido("Door não é one-way nem two-way, ou a atenção não é só ALTA")
    if not md.valores_de([alcance.texto], "Blast Radius"):
        raise Invalido("Blast Radius está sem texto")
    return CAMPO


def _risco_com_cartao(linhas):
    cartao = [linha for linha in md.trecho_da_secao(linhas, CARTAO) if linha.vale]
    textos = [linha.texto for linha in cartao]
    if CAMPO_NO_CARTAO not in [linha.crua for linha in cartao]:
        raise Invalido(f'o cartão não tem a linha "{CAMPO_NO_CARTAO}"')
    if md.valores_de(textos, "Door") not in (["one-way"], ["two-way"]):
        raise Invalido("o cartão não tem um só Door, one-way ou two-way")
    if len(md.valores_de(textos, "Blast Radius")) != 1:
        raise Invalido("o cartão não tem um só Blast Radius com texto")
    _campos_do_risco(linhas, ROTULOS[-1:])
    return CAMPO_NO_CARTAO


def metadados(corpo, head):
    linhas = md.linhas_do_corpo(corpo)
    com_cartao = _tem_cartao(linhas)
    _secoes(linhas, (CARTAO, *SECOES) if com_cartao else SECOES)
    _prova(linhas, corpo, head)
    campo = _risco_com_cartao(linhas) if com_cartao else _risco_sem_cartao(linhas)
    textos = [linha.texto for linha in linhas if linha.vale]
    if md.valores_de(textos, "Atenção") != ["ALTA"] or registro.falta_da_categoria(textos, registro.ler_categorias()):
        raise Invalido("há outra linha de atenção, ou a categoria não está na lista")
    originais = corpo.split("\n")
    if originais.count(campo) != 1 or originais.count(TITULO) != 1:
        raise Invalido(f"a linha {campo} ou {TITULO} se repete")
    return {originais.index(campo) + 1, originais.index(TITULO) + 1}
