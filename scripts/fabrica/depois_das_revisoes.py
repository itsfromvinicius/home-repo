import os
import re
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

from scripts.fabrica import atualiza_git, juncao, laco, rigor, rodadas, segunda
from scripts.fabrica import repo_de_trabalho as rt
from scripts.freios.github_api import SO_TEXTO, ler_pr
from scripts.freios.registro_da_pr import (
    com_veredito,
    de_seguranca,
    do_head_de,
    grave,
    ler_registro,
    risco_do_revisor,
    veredito_que_reprova,
)
from scripts.freios.sim_no_pedido import porta_herdada

REVISOR = "depois das revisões"
LISTADOS = 8
ENTROU = re.compile(r"(?m)^Sem terceira revisão\. Commit revisado: [0-9a-f]{40}\. Entrou depois: (.+)\.$")


class Novo(NamedTuple):
    revisado: str
    registro: str
    commits: tuple
    arquivos: tuple
    codigo: bool


def revisado(registros, head):
    for registro in reversed(registros):
        dele = getattr(registro, "revisao_do_dono", None)
        if dele and dele != head and do_head_de(com_veredito([registro]), dele):
            return dele, registro
    return None, None


def julgado(dados, head):
    registros = dados["registros"]
    if veredito_que_reprova(com_veredito(registros), head):
        return True
    return rigor.clean(registros, head, dados.get("autor"))


def de_pessoa(commit):
    for quem, papel in (("author", "AUTHOR"), ("committer", "COMMITTER")):
        dito = commit["commit"][quem]
        if (dito.get("name"), dito.get("email")) != (
            atualiza_git.IDENTIDADE[f"GIT_{papel}_NAME"],
            atualiza_git.IDENTIDADE[f"GIT_{papel}_EMAIL"],
        ):
            return True
    return False


def novo(cliente, numero, dados, head):
    sha, registro = revisado(dados["registros"], head)
    if not sha:
        return None
    base = dados.get("base") or "main"
    lidas = [cliente.pedir("GET", f"compare/{base}...{um}") for um in (sha, head)]
    antes, depois = map(juncao.linhas_da_proposta, lidas)
    if antes is None or depois is None or any(len(um["commits"]) != um["total_commits"] for um in lidas):
        return Novo(sha, registro, (), tuple(dados["arquivos"]), True)
    lidos = {um["sha"] for um in lidas[0]["commits"]}
    entrou = tuple(um for um in lidas[1]["commits"] if um["sha"] not in lidos)
    mudados = tuple(sorted(nome for nome in antes.keys() | depois.keys() if antes.get(nome) != depois.get(nome)))
    aprovadas_iguais = not mudados and rigor.clean(dados["registros"], sha, dados.get("autor"))
    if not aprovadas_iguais and not any(map(de_pessoa, entrou)):
        return None
    return Novo(sha, registro, entrou, mudados, any(map(segunda.e_codigo, mudados)))


def velhos(cliente, pr, revisoes):
    if not laco.acabou(revisoes) or not (novos := commits_da_pessoa(cliente, pr)):
        return set()
    consertos = rodadas.todas(rt.cliente_da_fabrica(cliente), "agent-implement-pr.yml", pr)
    return {str(um.get("id")) for um in consertos if um.get("head_sha") not in novos}


def liberou(ambiente, evento, motivo):
    if not motivo or evento["label"]["name"] != "agent:review" or motivo == segunda.SEM_MOTIVO:
        return False
    with open(ambiente["GITHUB_OUTPUT"], "a", encoding="utf-8") as saida:
        saida.write("limpo=sim\n")
    return True


def commits_da_pessoa(cliente, pr):
    dados = ler_pr(cliente, pr["number"])
    if julgado(dados, dados["head"]):
        return None
    feito = novo(cliente, pr["number"], dados, dados["head"])
    return feito and {um["sha"] for um in feito.commits}


def perigosos(nomes):
    return [nome for nome in nomes if not segunda.de_teste(nome) and (grave([nome]) or rigor.trava_da_fabrica(nome))]


def seguranca_aberta(feito):
    if not veredito_que_reprova(com_veredito([feito.registro]), feito.revisado):
        return False
    return any(map(de_seguranca, ler_registro(feito.registro)[1]))


def achado_sem_conserto(feito):
    if feito.codigo or not veredito_que_reprova(com_veredito([feito.registro]), feito.revisado):
        return False
    _, achados, erros = ler_registro(feito.registro)
    return bool(erros) or not achados or any(um.conserta and um.arquivo not in feito.arquivos for um in achados)


def limpo(texto):
    return " ".join(texto.replace("|", "/").replace("<!--", "").replace("`", "'").split())[:100]


def o_que_entrou(feito):
    ditos = [f"{um['sha'][:8]} {limpo(um['commit']['message'].partition(chr(10))[0])}" for um in feito.commits]
    nomes = ", ".join(limpo(nome) for nome in feito.arquivos[:LISTADOS]) or "nenhuma linha que a PR muda contra a main"
    resto = len(feito.arquivos) - LISTADOS
    return f"{'; '.join(ditos[-LISTADOS:])}; mexeu em {nomes}{f' e mais {resto}' if resto > 0 else ''}"


def pedido_ao_implementador(feito):
    texto = (
        f"The two reviews are spent. A person pushed code after the reviewed commit {feito.revisado}: "
        f"{o_que_entrou(feito)}. Read `git diff {feito.revisado}...HEAD`. The test must fail by assertion on the "
        "reviewed commit and pass now. If that push already brings such a test, cite it and still deliver one "
        "commit, with `git commit --allow-empty`: without a commit the factory measures nothing and the run fails."
    )
    if veredito_que_reprova(com_veredito([feito.registro]), feito.revisado):
        texto += f"\n\n### Review record of {feito.revisado}\n\n{feito.registro}"
    return texto


def nota(feito, provas):
    linhas = [f"Sem terceira revisão. Commit revisado: {feito.revisado}. Entrou depois: {o_que_entrou(feito)}."]
    linhas.append("Os checks deste commit continuam obrigatórios.")
    if not feito.codigo:
        linhas.append(f"\n{SO_TEXTO}{feito.revisado}")
    return "\n".join(linhas) + provas


def publicar(ambiente, dados, feito, extra):
    revisor, provas = extra
    pareceres = do_head_de(com_veredito([feito.registro]), feito.revisado)
    pessoa = "sim" if perigosos(feito.arquivos) else juncao.herdado(pareceres, "Exige pessoa")
    achados, arquivo = Path("/tmp/achados.json"), Path("/tmp/achados.md")
    achados.write_text("[]", encoding="utf-8")
    arquivo.write_text(nota(feito, provas), encoding="utf-8")
    comando = [sys.executable, "-m", "scripts.freios.registrar_na_pr", "revisao", "--publicar"]
    comando += ["--pr", str(ambiente["PR_NUMBER"]), "--head", dados["head"], "--autor", "agent-implement-pr"]
    comando += ["--revisor", f"{revisor} (execução {ambiente['GITHUB_RUN_ID']})"]
    comando += ["--risco", risco_do_revisor(dados["registros"], feito.revisado)]
    comando += ["--muda-produto", juncao.herdado(pareceres, "Muda o produto"), "--exige-pessoa", pessoa]
    comando += [*porta_herdada(pareceres), "--achados", str(achados), "--nota", str(arquivo)]
    token = ambiente.get("MUTACAO_PAT") or ambiente.get("GH_TOKEN") or ""
    filho = dict(os.environ, GITHUB_REPOSITORY=ambiente["GITHUB_REPOSITORY"], GITHUB_TOKEN=token)
    dito = subprocess.run(comando, env=filho, capture_output=True, text=True, encoding="utf-8", check=False).stdout
    return "Publicado; " in dito


def dizer_o_que_muda(cliente, numero, feito):
    if perigosos(feito.arquivos):
        texto = f"<!-- fabrica:sim-do-conserto -->\nO que muda: {o_que_entrou(feito)}"
        cliente.pedir("POST", f"issues/{numero}/comments", {"body": texto})


def entrou_neste_commit(dados):
    oficiais = [um for um in dados["registros"] if getattr(um, "revisao_do_dono", None)]
    do_head = [um for um in oficiais if um.revisao_do_dono == dados["head"]]
    return next((dito[1] for um in reversed(do_head) if (dito := ENTROU.search(um))), None)


def registrado_depois(dados):
    head = dados["head"]
    marcas = ("Commit revisado: ", REVISOR)
    return any(
        getattr(um, "revisao_do_dono", None) == head and any(marca in um for marca in marcas)
        for um in dados["registros"]
    )
