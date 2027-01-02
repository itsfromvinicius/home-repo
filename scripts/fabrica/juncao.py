import functools
import os
import subprocess
import sys
from pathlib import Path
from time import sleep

from scripts.fabrica import estado, rigor, segunda
from scripts.fabrica import repo_de_trabalho as rt
from scripts.fabrica.atualiza_prova import PROVADA, codigo_novo, mudanca_perdida
from scripts.freios.github_api import Cliente, ler_pr, ler_prova
from scripts.freios.registro_da_pr import (
    COMPLETA,
    DEPOIS,
    com_veredito,
    da_fabrica,
    do_head_de,
    falta_da_prova,
    prova_depois_de_entrar,
    risco_do_revisor,
)
from scripts.freios.registro_texto import igual, valores_de
from scripts.freios.sim_no_pedido import nomes_de, porta_herdada


def estava_aprovado(dados, antes):
    registros, autor = dados["registros"], dados["autor"]
    if not rigor.clean(registros, antes, autor):
        return False
    return not rigor.falta_independente(registros, dados["arquivos"], antes, autor)


def so_a_juncao(cliente, antes, base, novo):
    lido = cliente.pedir("GET", f"commits/{novo}")
    return [pai["sha"] for pai in lido["parents"]] == [antes, base] and da_fabrica(lido)


def ler_publicada(cliente, numero, antes):
    for tentativa in range(4):
        if tentativa:
            sleep(3)
        dados = ler_pr(cliente, numero)
        if dados["head"] != antes:
            break
    return dados


def herdado(pareceres, campo):
    ditos = [valor for textos in pareceres for valor in valores_de(textos, campo)]
    return next((forte for forte in ("sim", "dúvida", "não") if any(igual(v, forte) for v in ditos)), "dúvida")


def prova_herdada(cliente, numero, dados, antes):
    if prova := ler_prova(cliente, numero, dict(dados, head=antes)):
        return prova
    if falta_da_prova(dados["corpo"], antes):
        return "nenhuma"
    return DEPOIS if prova_depois_de_entrar(dados["corpo"]) else COMPLETA


def publicar(ambiente, registros):
    antes, novo = ambiente["HEAD_SHA"], ambiente["NOVO"]
    pareceres = do_head_de(com_veredito(registros), antes)
    achados, nota = Path("/tmp/achados.json"), Path("/tmp/achados.md")
    achados.write_text("[]", encoding="utf-8")
    nota.write_text(
        f"Sem nova revisão. A Fábrica juntou a principal ({ambiente['BASE_SHA']}) ao commit aprovado {antes}, "
        "sem outro commit no meio. Os checks deste commit continuam obrigatórios.",
        encoding="utf-8",
    )
    comando = [sys.executable, "-m", "scripts.freios.registrar_na_pr", "revisao", "--publicar"]
    comando += ["--pr", ambiente["PR_NUMBER"], "--head", novo, "--autor", "agent-update-branch"]
    comando += ["--revisor", f"{rigor.REVISOR_DA_JUNCAO} (execução {ambiente['GITHUB_RUN_ID']})"]
    comando += ["--risco", risco_do_revisor(registros, antes)]
    comando += ["--muda-produto", herdado(pareceres, "Muda o produto")]
    comando += ["--exige-pessoa", herdado(pareceres, "Exige pessoa"), *porta_herdada(pareceres)]
    comando += ["--achados", str(achados), "--nota", str(nota)]
    dito = subprocess.run(comando, capture_output=True, text=True, encoding="utf-8", check=False).stdout
    if "Publicado; " not in dito:
        raise SystemExit("o registrador não confirmou a publicação da junção")


PERGUNTA = (
    "A junção da principal trouxe código novo sem teste que o prove, ou perdeu parte da mudança desta PR, "
    "que já teve duas revisões.\n\n"
    "Decisão nova: posso mesclar assim que os checks ficarem verdes, ou o chief deve conferir "
    "e escrever o teste antes? Recomendo conferir antes."
)


def linhas_da_proposta(lida):
    arquivos = lida["files"]
    if len(arquivos) >= segunda.CHEIA:
        return None
    return {
        nome: segunda.so_o_mudado(um["patch"]) if "patch" in um else um.get("sha")
        for um in arquivos
        for nome in nomes_de([um])
    }


def iguais_as_aprovadas(cliente, dados, lidos):
    ler = functools.cache(
        lambda sha: linhas_da_proposta(cliente.pedir("GET", f"compare/{dados.get('base') or 'main'}...{sha}"))
    )
    aprovados = (sha for _, sha, _ in reversed(lidos) if estava_aprovado(dados, sha))
    return any(ler(sha) is not None and ler(sha) == ler(dados["head"]) for sha in aprovados)


def sem_terceira_revisao(cliente, numero, dados):
    da_juncao = rigor.REVISOR_DA_JUNCAO.lower()
    lidos = list(rigor.revisoes_independentes(dados["registros"], dados["autor"]))
    if len({(revisor, head) for revisor, head, _ in lidos if not revisor.startswith(da_juncao)}) < 2:
        return print("entrou código novo sem teste ou sumiu parte da mudança: segue para a revisão")
    if iguais_as_aprovadas(cliente, dados, lidos):
        return print("as linhas contra a principal são as aprovadas: o passo segue sem pergunta")
    pr = cliente.pedir("GET", f"pulls/{numero}")
    estado.na_pr(estado.gh, pr, estado.PESSOA, motivo="junção que precisa de leitura depois de duas revisões")
    estado.gh("pr", "comment", str(numero), "--body", PERGUNTA)
    return None


def registrar(ambiente):
    cliente, numero = Cliente(ambiente), ambiente["PR_NUMBER"]
    antes, base, novo = ambiente["HEAD_SHA"], ambiente["BASE_SHA"], ambiente["NOVO"]
    dados = ler_publicada(cliente, numero, antes)
    if dados["head"] != novo:
        return print("a PR recebeu outro commit: a junção não herda a aprovação")
    aprovado = estava_aprovado(dados, antes)
    if not so_a_juncao(cliente, antes, base, novo):
        return print("o commit novo não é só a junção da Fábrica: não herda a aprovação")
    sem_prova = codigo_novo(antes, base, novo) and ambiente.get("PROVA") != PROVADA
    if sem_prova or mudanca_perdida(antes, base, novo):
        return sem_terceira_revisao(cliente, numero, dados)
    if not aprovado:
        return print("o commit anterior não estava aprovado: a junção segue para a revisão")
    prova = prova_herdada(cliente, numero, dados, antes)
    publicar(ambiente, dados["registros"])
    with open(ambiente["GITHUB_OUTPUT"], "a", encoding="utf-8") as saida:
        print(f"selo={novo} {prova}", file=saida)
    return None


if __name__ == "__main__":
    registrar(dict(rt.entrar(os.environ)))
