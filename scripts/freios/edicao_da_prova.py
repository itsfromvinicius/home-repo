import re

from scripts.freios import registro_da_pr as registro
from scripts.freios.registro_texto import fim_da_secao, igual, linhas_do_corpo, linhas_que_valem, valores_de

FIM = "<!-- fim-da-prova-real -->"
RODAPE = re.compile(r"^(?:categoria\s*:|built unattended by )", re.I)


class ProvaAmbigua(ValueError):
    pass


def inicio_unico(linhas):
    titulos = [i for i, linha in enumerate(linhas) if linha.nivel and igual(linha.texto, registro.SECAO_DA_PROVA)]
    if not titulos:
        return None
    if len(titulos) != 1 or linhas[titulos[0]].nivel != 2:
        raise ProvaAmbigua("use uma única seção de nível 2 para a prova")
    return titulos[0]


def rodape(linha):
    return linha.vale and (
        linha.crua.strip() == "---"
        or registro.LINHA_DE_FECHAMENTO.match(linha.texto)
        or igual(linha.texto, registro.SEM_ISSUE)
        or RODAPE.match(linha.texto)
    )


def fim_antigo(linhas, inicio, limite, originais):
    conteudo = []
    for i in range(inicio + 1, limite):
        if rodape(linhas[i]):
            break
        if not linhas[i].vale or linhas[i].nivel or originais[i].strip() != linhas[i].crua.strip():
            raise ProvaAmbigua(f"a prova antiga tem marcação; indique o fim da nota com {FIM}")
        if linhas[i].crua.strip():
            conteudo.append(i)
    heads = valores_de([linhas[i].texto for i in conteudo], "Head")
    if len(heads) == 1 and 2 <= len(conteudo) <= 3:
        marca, head = (linhas[i].crua.strip() for i in conteudo[:2])
        if marca == "BLOQUEADA-parcial" and len(conteudo) > 2:
            raise ProvaAmbigua(f"a nota parcial era opcional; indique o fim da prova com {FIM}")
        if marca in (registro.FRASE, "BLOQUEADA-parcial", registro.PROVA_DEPOIS) and re.fullmatch(
            r"Head: [0-9a-f]{40}", head
        ):
            return conteudo[-1]
    raise ProvaAmbigua(f"não sei onde termina a prova antiga; coloque {FIM} em uma linha após a nota")


def limites(corpo):
    linhas = linhas_do_corpo(corpo)
    inicio = inicio_unico(linhas)
    originais = re.split(r"\r?\n", corpo)
    if FIM not in corpo:
        if inicio is None:
            return None
        return inicio, fim_antigo(linhas, inicio, fim_da_secao(linhas, inicio), originais)
    antes, _, depois = corpo.partition(FIM)
    fim = antes.count("\n")
    if originais[fim] != FIM or FIM in depois or inicio is None or not inicio < fim < fim_da_secao(linhas, inicio):
        raise ProvaAmbigua("o fim da prova deve aparecer uma vez, sozinho, dentro da seção")
    trecho = linhas[inicio + 1 : fim]
    if not linhas_do_corpo(antes + "## Limite")[fim].nivel or any(rodape(linha) for linha in trecho):
        raise ProvaAmbigua("o fim da prova está oculto ou depois do rodapé")
    if len(valores_de([linha.texto for linha in trecho], "Head")) != 1:
        raise ProvaAmbigua("a prova deve indicar exatamente um commit")
    return inicio, fim


def corpo_com_a_prova(corpo, secao):
    trecho = limites(corpo)
    partes = re.split(r"(?<=\n)", corpo)
    if trecho is None:
        separador = "\n" if corpo.endswith("\n") else "\n\n"
        novo = corpo + separador + secao + "\n"
    else:
        inicio, fim = trecho
        quebra = partes[fim][len(partes[fim].rstrip("\r\n")) :]
        novo = "".join(partes[:inicio]) + secao + quebra + "".join(partes[fim + 1 :])
    limites(novo)
    return novo


def falta_no_corpo(pr):
    linhas = linhas_que_valem(pr.corpo)
    textos = [linha.texto for linha in linhas]
    quadro = registro.montar_quadro(textos, pr)
    if registro.cartao_exigido(pr):
        faltas = registro.faltas_do_cartao(pr.corpo)
        if faltas:
            return faltas[0]
    return (
        quadro.falta
        or registro.falta_do_caminho_sensivel(quadro)
        or registro.falta_da_issue(linhas, pr.repositorio)
        or (registro.exige_categoria(pr) and registro.falta_da_categoria(textos, registro.ler_categorias()))
    )
