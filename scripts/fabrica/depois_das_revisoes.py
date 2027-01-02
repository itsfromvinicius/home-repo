import os
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

from scripts.fabrica import juncao, rigor
from scripts.fabrica.atualiza_git import IDENTIDADE
from scripts.freios.github_api import SO_TEXTO, sim_herdado
from scripts.freios.registro_da_pr import (
    com_veredito,
    de_seguranca,
    do_head_de,
    grave,
    ler_registro,
    risco_do_revisor,
    veredito_que_reprova,
)

REVISOR = "depois das revisões"
LISTADOS = 8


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
        if (dito.get("name"), dito.get("email")) != (IDENTIDADE[f"GIT_{papel}_NAME"], IDENTIDADE[f"GIT_{papel}_EMAIL"]):
            return True
    return False


def juncao_limpa(numero, sha):
    pasta = os.environ.get("GITHUB_WORKSPACE") or "."
    try:
        sim_herdado.buscar(pasta, numero)
        return sim_herdado.antes_da_juncao(pasta, sha) is not None
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def nomes_do_commit(cliente, numero, commit):
    if len(commit.get("parents") or ()) > 1 and juncao_limpa(numero, commit["sha"]):
        return []
    arquivos = cliente.pedir("GET", f"commits/{commit['sha']}")["files"]
    return [nome for um in arquivos for nome in (um["filename"], um.get("previous_filename")) if nome]


def e_texto_ou_teste(nome):
    return nome.lower().endswith((".md", *rigor.TESTES_DE_TELA)) or rigor.de_teste(nome)


def novo(cliente, numero, dados, head):
    sha, registro = revisado(dados["registros"], head)
    if not sha:
        return None
    lida = cliente.pedir("GET", f"compare/{sha}...{head}")
    commits = lida["commits"]
    if lida["status"] != "ahead" or len(commits) != lida["total_commits"]:
        return Novo(sha, registro, tuple(commits), tuple(dados["arquivos"]), True)
    da_pr = {um["sha"] for um in cliente.pedir("GET", f"compare/main...{head}")["commits"]}
    entrou = tuple(um for um in commits if um["sha"] in da_pr)
    if not any(map(de_pessoa, entrou)):
        return None
    nomes = tuple(dict.fromkeys(nome for um in entrou for nome in nomes_do_commit(cliente, numero, um)))
    return Novo(sha, registro, entrou, nomes, not all(map(e_texto_ou_teste, nomes)))


def perigosos(nomes):
    return [nome for nome in nomes if not rigor.de_teste(nome) and (grave([nome]) or rigor.trava_da_fabrica(nome))]


def seguranca_aberta(feito):
    if not veredito_que_reprova(com_veredito([feito.registro]), feito.revisado):
        return False
    return any(map(de_seguranca, ler_registro(feito.registro)[1]))


def limpo(texto):
    return " ".join(texto.replace("|", "/").replace("<!--", "").replace("`", "'").split())[:100]


def o_que_entrou(feito):
    ditos = [f"{um['sha'][:8]} {limpo(um['commit']['message'].partition(chr(10))[0])}" for um in feito.commits]
    nomes = ", ".join(limpo(nome) for nome in feito.arquivos[:LISTADOS]) or "nenhum arquivo"
    resto = len(feito.arquivos) - LISTADOS
    return f"{'; '.join(ditos[-LISTADOS:])}; mexeu em {nomes}{f' e mais {resto}' if resto > 0 else ''}"


def pedido_ao_implementador(feito):
    texto = (
        f"The two reviews are spent. A person pushed code after the reviewed commit {feito.revisado}: "
        f"{o_que_entrou(feito)}. Read `git diff {feito.revisado}...HEAD`. The test must fail by assertion on the "
        "reviewed commit and pass now."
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
    comando += ["--achados", str(achados), "--nota", str(arquivo)]
    token = ambiente.get("MUTACAO_PAT") or ambiente.get("GH_TOKEN") or ""
    filho = dict(os.environ, GITHUB_REPOSITORY=ambiente["GITHUB_REPOSITORY"], GITHUB_TOKEN=token)
    dito = subprocess.run(comando, env=filho, capture_output=True, text=True, encoding="utf-8", check=False).stdout
    return "Publicado; " in dito


def dizer_o_que_muda(cliente, numero, feito):
    if perigosos(feito.arquivos):
        texto = f"<!-- fabrica:sim-do-conserto -->\nO que muda: {o_que_entrou(feito)}\n\nSó mescla com o sim do dono."
        cliente.pedir("POST", f"issues/{numero}/comments", {"body": texto})


def registrado_depois(dados):
    head = dados["head"]
    marcas = ("Commit revisado: ", REVISOR)
    return any(
        getattr(um, "revisao_do_dono", None) == head and any(marca in um for marca in marcas)
        for um in dados["registros"]
    )
