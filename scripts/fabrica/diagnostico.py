import json
import re
import sys
from typing import NamedTuple

from scripts.fabrica import estado

PASSAGEIRA = "passageira"
RAMO_ATRASADO = "ramo atrasado"
CONFLITO = "conflito com a principal"
REPROVADO = "reprovado na PR"
DEFEITO = "defeito da Fábrica"
DECISAO = "decisão de pessoa"
DESCONHECIDA = "desconhecida"

DESTINOS = {
    PASSAGEIRA: "repetir uma vez no mesmo commit",
    RAMO_ATRASADO: "atualizar o ramo e pedir o mesmo trabalho",
    CONFLITO: "pedir agent:update-branch",
    REPROVADO: "pedir agent:implement com o erro",
    DEFEITO: "abrir ou reaproveitar issue da Fábrica",
    DECISAO: "parar e perguntar a quem decide",
    DESCONHECIDA: "parar e avisar o chief com o log",
}

ATUALIZACAO = "Run update-branch.ts"
REVISAO = "Review the pull request"


class Execucao(NamedTuple):
    evento: str
    ramo: str
    conclusao: str
    passos: frozenset
    log: str


class Diagnostico(NamedTuple):
    causa: str
    chave: str
    evidencia: str

    @property
    def destino(self):
        return DESTINOS[self.causa]


def linhas_sem_eco_do_script(log):
    for bruta in log.splitlines():
        texto = bruta.split("\t", 2)[-1].lstrip("﻿")
        texto = re.sub(r"^\d{4}-\d\d-\d\dT[\d:.]+Z ", "", texto)
        if not texto.startswith("\x1b[36;1m"):
            yield re.sub(r"\x1b\[[0-9;]*m", "", texto)


def achar(textos, padrao):
    return next((t.strip()[:200] for t in textos if re.search(padrao, t)), None)


def decisao(_execucao, textos):
    padrao = (
        r"^##\[error\]The agent changed \.github, which the factory does not push"
        r"|^##\[error\]Input required and not supplied"
        r"|^Missing required env var: \w*(TOKEN|KEY|SECRET|PAT)\b"
    )
    if prova := achar(textos, padrao):
        return Diagnostico(DECISAO, "regra-ou-segredo", prova)


def atrasado(execucao, textos):
    if not execucao.evento.startswith("pull_request") or REVISAO not in execucao.passos:
        return None
    if prova := achar(textos, r"^Missing required env var: "):
        return Diagnostico(RAMO_ATRASADO, "workflow-velho", prova)


def defeito(execucao, textos):
    if execucao.conclusao == "startup_failure":
        return Diagnostico(DEFEITO, "workflow-invalido", "startup_failure: o GitHub recusou o arquivo do workflow")
    for chave, padrao in (
        ("modulo-ausente", r"^\S*python3?: (Error while finding module|No module named) .*scripts\."),
        ("registro-nao-publicado", r"^##\[error\]o registrador não confirmou a publicação"),
    ):
        if prova := achar(textos, padrao):
            return Diagnostico(DEFEITO, chave, prova)
    if ATUALIZACAO in execucao.passos and (prova := achar(textos, r"Read-only file system")):
        return Diagnostico(DEFEITO, "somente-leitura", prova)


def conflito(_execucao, textos):
    if prova := achar(textos, r"^CONFLICT \(|^Automatic merge failed"):
        return Diagnostico(CONFLITO, "conflito", prova)


def reprovado(execucao, textos):
    prova = achar(textos, r"^FAILED \((failures|errors)=")
    if not prova:
        return None
    if execucao.evento.startswith("pull_request"):
        return Diagnostico(REPROVADO, "teste", prova)
    if execucao.evento == "push" and execucao.ramo == "main":
        return Diagnostico(DEFEITO, "teste-na-principal", prova)


def passageira(_execucao, textos):
    if achar(textos, r"^\s*(error: )?AgentError: claude-code exited"):
        if prova := achar(textos, r"^│\s+You've hit your (\w+ )?limit"):
            return Diagnostico(PASSAGEIRA, "cota", prova)
    for chave, padrao in (
        ("maquina", r"^##\[error\]The (hosted )?runner (has received a shutdown signal|lost communication)"),
        ("rede", r"^(fatal|error): .*(Could not resolve host|RPC failed|returned error: (429|502|503|504))"),
    ):
        if prova := achar(textos, padrao):
            return Diagnostico(PASSAGEIRA, chave, prova)


PESSOA_ANTES_DO_AUTOMATICO = (decisao, atrasado, defeito, conflito, reprovado, passageira)
SEM_LER_PROSA_DO_AGENTE = (decisao, defeito)


def diagnosticar(execucao):
    textos = list(linhas_sem_eco_do_script(execucao.log))
    regras = SEM_LER_PROSA_DO_AGENTE if ATUALIZACAO in execucao.passos else PESSOA_ANTES_DO_AUTOMATICO
    for regra in regras:
        if achado := regra(execucao, textos):
            return achado
    passos = ", ".join(sorted(execucao.passos)) or "sem passo identificado"
    prova = achar(textos, r"^##\[error\]") or "sem mensagem reconhecida"
    return Diagnostico(DESCONHECIDA, f"desconhecida: {passos}", prova)


def ler(numero, tentativa=None, gh=estado.gh):
    alvo = ["run", "view", str(numero)] + (["--attempt", str(tentativa)] if tentativa else [])
    dados = json.loads(gh(*alvo, "--json", "event,headBranch,conclusion,jobs"))
    passos = frozenset(
        passo["name"] for job in dados["jobs"] for passo in job["steps"] if passo["conclusion"] == "failure"
    )
    log = gh(*alvo, "--log-failed") if dados["jobs"] else ""
    return Execucao(dados["event"], dados["headBranch"], dados["conclusion"], passos, log)


def main(argumentos, gh=estado.gh):
    for argumento in argumentos:
        numero, _, tentativa = argumento.partition(":")
        achado = diagnosticar(ler(int(numero), int(tentativa) if tentativa else None, gh))
        print(f"{numero} | {achado.causa} | {achado.destino} | {achado.chave} | {achado.evidencia}")


if __name__ == "__main__":
    main(sys.argv[1:])
