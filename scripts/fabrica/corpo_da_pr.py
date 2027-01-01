from scripts.freios.registro_da_pr import CAMPOS, TITULO
from scripts.freios.registro_texto import igual, linhas_do_corpo, valores_de

DESTINO = "Summary"


def arrumar(corpo):
    linhas = linhas_do_corpo(corpo)
    cruas = corpo.split("\n")
    fim = fim_do_cartao(linhas)
    destino = next((i for i, linha in enumerate(linhas) if linha.nivel == 2 and igual(linha.texto, DESTINO)), None)
    if fim is None or destino is None or destino < fim:
        return corpo
    corte = next(i for i in range(fim, destino + 1) if linhas[i].nivel in (1, 2))
    solto = aparar(cruas[fim:corte])
    if not solto:
        return corpo
    entrega, resto = separar_entrega(aparar(cruas[destino + 1 :]), solto)
    ate_o_titulo = juntar_blocos(aparar(cruas[:fim]), cruas[corte : destino + 1])
    return "\n".join([*ate_o_titulo, *juntar_blocos(entrega, resto)]) + "\n"


def fim_do_cartao(linhas):
    primeira = next((linha for linha in linhas if linha.crua.strip()), None)
    if not primeira or primeira.nivel != 2 or not igual(primeira.texto, TITULO):
        return None
    onde = [next((i for i, linha in enumerate(linhas) if valores_de([linha.texto], campo)), None) for campo in CAMPOS]
    return None if None in onde else max(onde) + 1


def separar_entrega(resumo, solto):
    if resumo and e_entrega(resumo[0]):
        fim = next((i for i, crua in enumerate(resumo) if not crua.strip()), len(resumo))
        return resumo[:fim], juntar_blocos(solto, resumo[fim:])
    onde = next((i for i, crua in enumerate(solto) if e_entrega(crua)), None)
    if onde is None:
        return [], juntar_blocos(solto, resumo)
    fim = next((i for i in range(onde, len(solto)) if not solto[i].strip()), len(solto))
    return solto[onde:fim], juntar_blocos(aparar(solto[:onde] + solto[fim:]), resumo)


def e_entrega(crua):
    linha = linhas_do_corpo(crua)[0]
    return bool(valores_de([linha.texto], "Entrega"))


def juntar_blocos(antes, depois):
    depois = aparar(depois)
    return [*antes, "", *depois] if antes and depois else antes or depois


def aparar(cruas):
    cheias = [i for i, crua in enumerate(cruas) if crua.strip()]
    return cruas[cheias[0] : cheias[-1] + 1] if cheias else []
