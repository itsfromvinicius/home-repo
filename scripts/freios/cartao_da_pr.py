import re

from scripts.freios.registro_texto import igual, linhas_do_corpo, sem_caixa_nem_acento, trecho_da_secao, valores_de

TITULO = "Para decidir"
CAMPOS = (
    "Muda",
    "Blast Radius",
    "Desfazer",
    "Provado",
    "Falta provar",
    "Decisão",
    "Recomendo",
    "Tela",
    "Door",
    "Atenção",
)
LIMITE = 800
ATENCOES = ("BAIXA", "MÉDIA", "ALTA")


def faltas_do_cartao(corpo, *, formato=True):
    linhas = [linha for linha in linhas_do_corpo(corpo) if linha.crua.strip()]
    if not linhas or linhas[0].nivel != 2 or not igual(linhas[0].texto, TITULO):
        return [f'comece a PR com "## {TITULO}"']
    fim = next((i for i, linha in enumerate(linhas[1:], 1) if linha.nivel), len(linhas))
    bloco = linhas[1:fim]
    textos = list(dict.fromkeys(linha.texto for linha in bloco if linha.puro or (linha.vale and not formato)))
    faltas = []
    if formato and len("\n".join(linha.crua for linha in bloco)) > LIMITE:
        faltas.append(f"encurte o cartão para até {LIMITE} caracteres")
    if formato and (len(textos) != len(CAMPOS) or any(not linha.puro for linha in bloco)):
        faltas.append(f"deixe só as {len(CAMPOS)} linhas do cartão antes do próximo título")
    for campo in CAMPOS:
        if len(valores_de(textos, campo)) != 1:
            faltas.append(f'preencha a linha "{campo}:" no cartão; se repetir, use o mesmo valor')
    return faltas + faltas_dos_valores(textos, linhas)


def faltas_dos_valores(textos, linhas):
    faltas = []
    if valores_de(textos, "Door") not in (["two-way"], ["one-way"]):
        faltas.append("Door: use two-way ou one-way")
    if not any(igual(valor, nivel) for valor in valores_de(textos, "Atenção") for nivel in ATENCOES):
        faltas.append("Atenção: use BAIXA, MÉDIA ou ALTA")
    tela = valores_de(textos, "Tela")
    if tela and not igual(tela[0], "não muda"):
        provas = trecho_da_secao(linhas, "Evidence") or []
        imagens = [sem_caixa_nem_acento(linha.crua) for linha in provas if linha.vale]
        for momento in ("antes", "depois"):
            if not any(re.search(rf"!\[{momento}\]\(\S+\)", linha) for linha in imagens):
                faltas.append(f"tela alterada: inclua ![{momento}](URL) em Evidence")
    return faltas
