from scripts.freios.registro_da_pr import CAMPOS, TITULO
from scripts.freios.registro_texto import igual, linhas_do_corpo, valores_de

DESTINO = "Summary"


def arrumar(corpo):
    linhas = linhas_do_corpo(corpo)
    fim = fim_do_cartao(linhas)
    destino = next((i for i, linha in enumerate(linhas) if linha.nivel == 2 and igual(linha.texto, DESTINO)), None)
    if fim is None or destino is None or destino < fim:
        return corpo
    corte = next(i for i in range(fim, destino + 1) if linhas[i].nivel in (1, 2))
    todas = inteiras(corpo)
    solto = aparar(todas[fim:corte])
    if not solto:
        return corpo
    entrega, resto = separar_entrega(aparar(todas[destino + 1 :]), solto)
    ate_o_titulo = juntar_blocos(aparar(todas[:fim]), todas[corte : destino + 1])
    return "\n".join(linha.crua for linha in [*ate_o_titulo, *juntar_blocos(entrega, resto)]) + "\n"


def inteiras(corpo):
    cruas = corpo.split("\n")
    return [linha._replace(crua=crua) for linha, crua in zip(linhas_do_corpo(corpo), cruas, strict=True)]


def fim_do_cartao(linhas):
    primeira = next((linha for linha in linhas if linha.crua.strip()), None)
    if not primeira or primeira.nivel != 2 or not igual(primeira.texto, TITULO):
        return None
    onde = [next((i for i, linha in enumerate(linhas) if valores_de([linha.texto], campo)), None) for campo in CAMPOS]
    return None if None in onde else max(onde) + 1


def separar_entrega(resumo, solto):
    if resumo and e_entrega(resumo[0]):
        fim = fim_do_paragrafo(resumo, 0)
        return resumo[:fim], juntar_blocos(solto, resumo[fim:])
    onde = next((i for i, linha in enumerate(solto) if e_entrega(linha)), None)
    if onde is None:
        return [], juntar_blocos(solto, resumo)
    fim = fim_do_paragrafo(solto, onde)
    return solto[onde:fim], juntar_blocos(aparar(solto[:onde] + solto[fim:]), resumo)


def e_entrega(linha):
    return bool(valores_de([linha.texto], "Entrega"))


def fim_do_paragrafo(linhas, inicio):
    seguintes = range(inicio + 1, len(linhas))
    return next((i for i in seguintes if linhas[i].nivel or not linhas[i].texto), len(linhas))


def juntar_blocos(antes, depois):
    depois = aparar(depois)
    return [*antes, *linhas_do_corpo(""), *depois] if antes and depois else antes or depois


def aparar(linhas):
    cheias = [i for i, linha in enumerate(linhas) if linha.crua.strip()]
    return linhas[cheias[0] : cheias[-1] + 1] if cheias else []
