from scripts.fabrica import porta, porta_crew, porteiro
from scripts.freios.registro_da_pr import (
    SECAO_DA_PROVA,
    com_veredito,
    do_head_de,
    falta_da_prova,
    falta_da_revisao,
    falta_do_registro,
)
from scripts.freios.registro_texto import igual, linhas_do_corpo, sem_caixa_nem_acento, valores_de

RESERVADOS = (
    "config/logins.json",
    "model_routing.json",
    "repos.json",
    "scripts/agy_",
    "scripts/apagar_teste.py",
    "scripts/chave_pagina.py",
    "scripts/coletor/pessoa.py",
    "scripts/coletor/segredo.py",
    "scripts/linkedin_direto.py",
    "scripts/logins.py",
    "scripts/pagina_skills/",
    "scripts/pessoal",
    "scripts/pods/",
    "scripts/posts_x/",
    "scripts/robo_facebook/",
    "scripts/vps-",
    "scripts/video/observa/precos",
    "scripts/video/observa/cota.py",
    "scripts/video/publicar/",
)


def reservado(caminho):
    nome = sem_caixa_nem_acento(caminho)
    if nome.startswith(porteiro.CREW):
        return not porta_crew.comum(caminho)
    return nome.startswith(RESERVADOS) or any(regra.match(nome) for regra in porta.VETOS.values())


def confirma(textos, campo, valor):
    respostas = valores_de(textos, campo)
    return len(respostas) == 1 and igual(respostas[0], valor)


def provada(corpo, head):
    linhas = linhas_do_corpo(corpo)
    if sum(bool(l.nivel) and igual(l.texto, SECAO_DA_PROVA) for l in linhas) != 1:
        return False
    adiados = {"prova depois de entrar", "primeiro caso real", "provado agora"}
    if any(sem_caixa_nem_acento(l.texto.partition(":")[0].strip()) in adiados for l in linhas):
        return False
    return not falta_da_prova(corpo, head)


def recusa_do_corpo(pr):
    textos = porta.visiveis(pr.corpo)
    if not confirma(textos, "Falta provar", "nada"):
        return "o cartão não confirma que não falta provar nada"
    if not confirma(textos, "Tela", "não muda"):
        return "a tela mudou ou o cartão não confirma que ela não muda"
    if not confirma(textos, "Muda o produto", "não"):
        return "o autor não confirmou que o produto não muda"
    if not provada(pr.corpo, pr.head):
        return "falta prova real concluída neste head; Prova depois de entrar exige uma pessoa"
    return None


def recusa(pr):
    for caminho in pr.arquivos:
        if reservado(caminho):
            return f"caminho reservado à mescla manual, inclusive travas do crew: {porteiro.caminho_seguro(caminho)}"
    if motivo := recusa_do_corpo(pr):
        return motivo
    if falta_da_revisao(pr.registros, pr.head, pr.autor):
        return "falta revisão independente CLEAN neste head"
    for parecer in do_head_de(com_veredito(pr.registros), pr.head):
        if not confirma(parecer, "Exige pessoa", "não"):
            return "a revisão pede uma pessoa ou não dispensou a decisão humana"
        if falta_do_registro(parecer, pr.autor) or not confirma(parecer, "Muda o produto", "não"):
            return "a revisão independente não confirmou que o produto não muda"
    return None
