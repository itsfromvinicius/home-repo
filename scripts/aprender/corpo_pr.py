from scripts.freios import registro_da_pr as registro
from scripts.freios import registro_texto as md

CAMPO = "**Atenção:** " + "ALTA"
CARTAO = "Para decidir"
CAMPO_NO_CARTAO = f"- {CAMPO}"
TITULO = f"## {registro.SECAO_DA_PROVA}"
RISCO = "Merge Danger"
ROTULOS = ("**Door:** ", "**Blast Radius:** ", "**Atenção:** ", "**Categoria:** ")
SECOES = ("Summary", "Evidence", RISCO, registro.SECAO_DA_PROVA)
ROTULOS_DO_RISCO = (*ROTULOS, "**Muda o produto:**")
REPOSITORIO = "itsfromvinicius/home-repo"
TITULO_FIXO = "título fixo"
CAMPO_DO_MODELO = "campo do modelo"
TEXTO_LIVRE = "texto livre"


class Invalido(ValueError):
    pass


def _titulos(linhas):
    return [linha.crua for linha in linhas if linha.nivel in (1, 2)]


def _tem_cartao(linhas):
    return _titulos(linhas)[:1] == [f"## {CARTAO}"]


def _secoes(linhas, nomes):
    if _titulos(linhas) != [f"## {nome}" for nome in nomes]:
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
    if registro.falta_da_issue(secao[secao.index(campos[-1]) + 1 :], REPOSITORIO):
        raise Invalido("depois da Categoria falta Sem issue ou Closes com a URL completa")
    return campos


def _risco_sem_cartao(linhas):
    porta, alcance, campo, _ = _campos_do_risco(linhas, ROTULOS)
    if porta.crua not in ("**Door:** one-way", "**Door:** two-way") or campo.crua != CAMPO:
        raise Invalido("Door não é one-way nem two-way, ou a atenção não é só ALTA")
    if not md.valores_de([alcance.texto], "Blast Radius"):
        raise Invalido("Blast Radius está sem texto")
    return CAMPO


def _risco_com_cartao(linhas, corpo):
    cartao = [linha for linha in md.trecho_da_secao(linhas, CARTAO) if linha.vale]
    textos = [linha.texto for linha in cartao]
    if CAMPO_NO_CARTAO not in [linha.crua for linha in cartao]:
        raise Invalido(f'o cartão não tem a linha "{CAMPO_NO_CARTAO}"')
    faltas = registro.faltas_do_cartao(corpo)
    if faltas:
        raise Invalido("; ".join(faltas))
    for rotulo in ("Door", "Blast Radius"):
        if len(md.valores_distintos(textos, rotulo)) > 1:
            raise Invalido(f"a linha {rotulo} difere no subtítulo; use o mesmo valor do cartão")
    _campos_do_risco(linhas, ROTULOS[-1:])
    return CAMPO_NO_CARTAO


def metadados(corpo, head):
    linhas = md.linhas_do_corpo(corpo)
    com_cartao = _tem_cartao(linhas)
    _secoes(linhas, (CARTAO, *SECOES) if com_cartao else SECOES)
    _prova(linhas, corpo, head)
    campo = _risco_com_cartao(linhas, corpo) if com_cartao else _risco_sem_cartao(linhas)
    textos = [linha.texto for linha in linhas if linha.vale]
    if md.valores_de(textos, "Atenção") != ["ALTA"] or registro.falta_da_categoria(textos, registro.ler_categorias()):
        raise Invalido("há outra linha de atenção, ou a categoria não está na lista")
    originais = corpo.split("\n")
    if originais.count(campo) != 1 or originais.count(TITULO) != 1:
        raise Invalido(f"a linha {campo} ou {TITULO} se repete")
    return {originais.index(campo) + 1, originais.index(TITULO) + 1}


def _bloco_do_cartao(linhas):
    secao = md.trecho_da_secao(linhas, CARTAO)
    fim = next((i for i, linha in enumerate(secao) if linha.nivel), len(secao))
    return [linha for linha in secao[:fim] if linha.crua.strip()]


def _linha_da_issue(linha):
    return registro.falta_da_issue([linha], REPOSITORIO) is None


def _campos_da_prova(linhas):
    secao = md.trecho_da_secao(linhas, registro.SECAO_DA_PROVA)
    prova = [linha for linha in secao if registro.linhas_da_prova([linha])]
    depois = registro.marca_de_prova_depois([linha.texto for linha in prova])
    rotulos = ("Head", *(registro.CAMPOS_DA_PROVA_DEPOIS if depois else ()))
    return [
        linha
        for linha in prova
        if registro.marca_de_prova_depois([linha.texto]) or any(md.valores_de([linha.texto], r) for r in rotulos)
    ]


def _campos_do_modelo(linhas):
    cartao = _bloco_do_cartao(linhas) if _tem_cartao(linhas) else []
    secao = md.trecho_da_secao(linhas, RISCO)
    risco = [linha for linha in secao if linha.crua.startswith(ROTULOS_DO_RISCO) or _linha_da_issue(linha)]
    return [linha for linha in (*cartao, *risco, *_campos_da_prova(linhas)) if linha.vale]


def origens(corpo):
    linhas = md.linhas_do_corpo(corpo)
    campos = {id(linha) for linha in _campos_do_modelo(linhas)}
    return {
        numero: TITULO_FIXO if linha.nivel in (1, 2) else CAMPO_DO_MODELO if id(linha) in campos else TEXTO_LIVRE
        for numero, linha in enumerate(linhas, 1)
    }
