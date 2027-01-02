import json
import os
import re
import subprocess
import sys
from typing import NamedTuple

from scripts.fabrica import entrada, estado, laco, motivo, paradas, rigor, travas
from scripts.fabrica import repo_de_trabalho as rt
from scripts.freios import execucao_da_pr, saida_utf8, sim_no_pedido
from scripts.freios.github_api import LIMITE_DE_USO, SEM_PERMISSAO, Cliente, ler_pr
from scripts.freios.registro_da_pr import (
    Pr,
    com_veredito,
    decidir,
    do_head_de,
    falta_da_prova_no_head,
    grave,
    pr_lida,
    sim_registrado,
    veredito_que_reprova,
    veto,
)
from scripts.freios.registro_texto import igual, linhas_que_valem, valores_de

PASSAGEIRA = "passageira"
RAMO_ATRASADO = "ramo atrasado"
CONFLITO = "conflito com a principal"
REPROVADO = "reprovado na PR"
DEFEITO = "defeito da Fábrica"
DECISAO = "decisão de pessoa"
TETO = "teto de rodadas"
SEM_REGISTRO = "CLEAN sem registro ou prova"
SEM_SIM = "aprovação do dono pendente"
DESCONHECIDA = "desconhecida"
SEM_COMMIT = "agente terminou sem commit"
TEMPO = "tempo esgotado"
MORTO = "processo morto à força"
NAO_GRAVADO = "trabalho não gravado"
CANCELADA = "execução cancelada"

DESTINOS = {
    PASSAGEIRA: "repetir uma vez no mesmo commit",
    RAMO_ATRASADO: "atualizar o ramo e pedir o mesmo trabalho",
    CONFLITO: "pedir agent:update-branch",
    REPROVADO: "pedir agent:implement com o erro",
    DEFEITO: "abrir ou reaproveitar issue da Fábrica",
    DECISAO: "parar e perguntar a quem decide",
    TETO: "encaminhar revisão independente fora do robô; se a mesma falha voltar, chief",
    SEM_REGISTRO: "pedir a quem prova e registra; não é defeito da PR",
    SEM_SIM: "pergunta curta ao dono, com o que não foi provado",
    DESCONHECIDA: "parar e avisar o chief com o log",
    SEM_COMMIT: "pedir o diagnóstico a um agente que só lê",
    TEMPO: "repetir uma vez; se voltar, chief",
    MORTO: "repetir uma vez; se voltar, chief conferir memória e tempo",
    NAO_GRAVADO: "repetir uma vez; se voltar, chief",
    CANCELADA: "repetir uma vez; se voltar, chief",
}

ATUALIZACAO = "Run update-branch.ts"
REVISAO = "Review the pull request"
DA_PRINCIPAL = "pr-pela-principal"
CONFEREM_O_COMMIT = {"Check the agent committed", "Pack the commits, the text and the screenshots"}
DO_AGENTE = {"Build the ticket", "Fix the pull request", REVISAO, "Explore"}


class Execucao(NamedTuple):
    evento: str
    ramo: str
    conclusao: str
    passos: frozenset
    log: str
    em_dia: bool = False
    avisos: tuple = ()
    head: str = ""


class Diagnostico(NamedTuple):
    causa: str
    chave: str
    evidencia: str
    travada: bool = False

    @property
    def destino(self):
        return DESTINOS[DESCONHECIDA if self.travada else self.causa]


def linhas_sem_eco_do_script(log):
    for bruta in log.splitlines():
        texto = bruta.split("\t", 2)[-1].lstrip("﻿")
        texto = re.sub(r"^\d{4}-\d\d-\d\dT[\d:.]+Z ", "", texto)
        if not texto.startswith("\x1b[36;1m"):
            yield re.sub(r"\x1b\[[0-9;]*m", "", texto)


def linha_inteira(textos, padrao):
    return next((t.strip() for t in textos if re.search(padrao, t)), None)


def achar(textos, padrao):
    linha = linha_inteira(textos, padrao)
    return linha and linha[:200]


FLUXO_RECUSADO = "fluxo-recusado"


def decisao(_execucao, textos):
    if prova := achar(textos, r"^##\[error\]The agent changed .+, which the factory does not push"):
        return Diagnostico(DECISAO, FLUXO_RECUSADO, prova)
    padrao = (
        r"^##\[error\]Input required and not supplied"
        r"|^Missing required env var: \w*(TOKEN|KEY|SECRET|PAT)\b"
        r"|^##\[error\]Missing FACTORY_PAT"
        r"|\(o valor não é mostrado\)"
        r"|^(remote|fatal): .*(Permission denied|returned error: 40[13])"
        r"|^(API Error: )?.*(credit balance is too low|spending limit reached)"
    )
    if prova := achar(textos, padrao) or achar([variavel_ausente(textos) or ""], NOME_DE_SEGREDO):
        return Diagnostico(DECISAO, "regra-ou-segredo", prova)


NOME_DE_SEGREDO = r"(TOKEN|KEY|SECRET|PAT)'$"
TESTE_OU_MUTACAO = r"^FAILED \((failures|errors)=|^REPROVADO: \d+ sobreviventes"


def variavel_ausente(textos):
    if achar(textos, TESTE_OU_MUTACAO) or not achar(textos, r"\b(environ|env)\["):
        return None
    if quebra := erro_da_fabrica(textos):
        return achar([quebra.erro.string], r"^KeyError: '[A-Z][A-Z0-9_]+'$")


PRAZO_DO_JOB = r"^The job has exceeded the maximum execution time"
AVISOS_DO_GITHUB = (
    (CANCELADA, "por-pessoa", r"^The run was canceled by @"),
    (CANCELADA, "pela-fila", r"^Canceling since a higher priority waiting request"),
    (TEMPO, "prazo-do-job", PRAZO_DO_JOB),
)


def interrompida(execucao, textos):
    for causa, chave, padrao in AVISOS_DO_GITHUB:
        if prova := achar(execucao.avisos, padrao):
            return Diagnostico(causa, chave, prova)
    for codigo, causa, chave in ((124, TEMPO, "prazo-do-agente"), (137, MORTO, "morto-a-forca")):
        fim = rf"^##\[error\]Process completed with exit\scode\s{codigo}\b"
        if execucao.passos & DO_AGENTE and (prova := achar(textos, fim)):
            return Diagnostico(causa, chave, prova)
    if execucao.passos & CONFEREM_O_COMMIT and (
        prova := achar(textos, r"^##\[error\]The (agent|review) left uncommitted changes")
    ):
        return Diagnostico(NAO_GRAVADO, "sem-gravar", prova)


def atrasado(execucao, textos):
    if not execucao.evento.startswith("pull_request"):
        return None
    prova = REVISAO in execucao.passos and achar(textos, r"^Missing required env var: ")
    if prova := prova or variavel_ausente(textos):
        if execucao.em_dia:
            return Diagnostico(DEFEITO, "variavel-em-ramo-em-dia", prova)
        return Diagnostico(RAMO_ATRASADO, "workflow-velho", prova)


def defeito(execucao, textos):
    if execucao.conclusao == "startup_failure":
        return Diagnostico(DEFEITO, "workflow-invalido", "startup_failure: o GitHub recusou o arquivo do workflow")
    for chave, padrao in (
        ("modulo-ausente", r"^\S*python3?: (Error while finding module|No module named) .*scripts\."),
        ("registro-nao-publicado", r"^##\[error\]o registrador não confirmou a publicação"),
        ("registro-recusado", r"^##\[error\]o registrador não aceitou os achados"),
    ):
        if prova := achar(textos, padrao):
            return Diagnostico(DEFEITO, chave, prova)
    if ATUALIZACAO in execucao.passos and (prova := achar(textos, r"Read-only file system")):
        return Diagnostico(DEFEITO, "somente-leitura", prova)


def conflito(_execucao, textos):
    if prova := achar(textos, r"^CONFLICT \(|^Automatic merge failed"):
        return Diagnostico(CONFLITO, "conflito", prova)


def com_o_teste(chave, textos):
    padrao = r"^(?:(?:FAIL|ERROR): \w+ \(|\s*FAIL\s+(?=\S+\.ts\b))([\w./-]+)"
    achados = (re.search(padrao, texto) for texto in textos)
    return next((f"{chave}: {achado[1]}" for achado in achados if achado), chave)


SO_NA_MAIN = (
    r"^\s*(Test Files|Tests)\s+\d+ failed\b|^ℹ fail [1-9]"
    r"|^os testes abriram \S+: |^REPROVADO scripts/\S+: |[.]{3} skipped "
)


def reprovado(execucao, textos):
    na_main = execucao.evento in ("push", "schedule") and execucao.ramo == "main"
    prova = achar(textos, TESTE_OU_MUTACAO) or (achar(textos, SO_NA_MAIN) if na_main else None)
    if not prova:
        return None
    if execucao.evento.startswith(("pull_request", DA_PRINCIPAL)):
        return Diagnostico(REPROVADO, com_o_teste("teste", textos), prova)
    if na_main:
        return Diagnostico(DEFEITO, com_o_teste("teste-na-principal", textos), prova)


REDE_NO_GIT_OU_GH = (
    r"^(fatal|error): .*(Could not resolve host|RPC failed|returned error: (429|502|503|504))"
    r"|^gh: .*HTTP (429|502|503|504)|^error connecting to api\.github\.com"
)
REDE_NO_COMANDO = rf"{REDE_NO_GIT_OU_GH}|^HTTP (429|502|503|504): "
REDE_NA_EXCECAO = (
    r"URLError: <urlopen error|HTTP Error (429|502|503|504)\b"
    r"|^(\w+\.)*(Connection\w*Error|TimeoutError|RemoteDisconnected|gaierror)\b"
)
EXCECAO = r"^((?:\w+\.)*(?:\w*(?:Error|Exception)|ErroDoGitHub|gaierror|RemoteDisconnected))\b"
GIT_OU_GH = r"CalledProcessError: Command '(\[')?(git|gh)[' ]"
ERRO_DO_COMANDO = r"^(fatal|error|gh|GraphQL|HTTP \d+): |^error connecting to |^\s*! \["
SO_CONSEQUENCIA = (
    r"^(fatal|error): (the remote end hung up|early EOF|failed to push some refs"
    r"|fetch-pack: invalid index-pack output|index-pack failed|could not fetch |\d+ bytes of body are still expected)"
)
RECUSA = (
    r"\b(o GitHub respondeu|HTTP Error) (401|403|500)\b|^(gh: .*\()?HTTP (401|403|500)\b"
    r"|^gh: .*(rate limit|Resource not accessible)|^GraphQL: (?!Could not resolve to )"
)
MOTIVOS_DA_RECUSA = (
    (PASSAGEIRA, "limite-do-github", rf"{LIMITE_DE_USO}$|rate limit|submitted too quickly"),
    (DECISAO, "permissao-no-github", rf"{SEM_PERMISSAO}$|Resource not accessible"),
    (DESCONHECIDA, "desconhecida: recusa do GitHub sem motivo", ""),
)
ENCADEADA = r"^(During handling of the above exception|The above exception was the direct cause)"


class Quebra(NamedTuple):
    arquivo: str
    erro: re.Match
    raiz: str
    antes: list


def ultimo_erro_do_comando(quebra):
    if not re.search(GIT_OU_GH, quebra.raiz):
        return []
    erros = [t for t in quebra.antes if re.search(ERRO_DO_COMANDO, t) and not re.search(SO_CONSEQUENCIA, t)]
    return erros[-1:]


def rede_na_raiz(quebra):
    if re.search(REDE_NA_EXCECAO, quebra.raiz):
        return quebra.raiz.strip()[:200]
    return achar(ultimo_erro_do_comando(quebra), REDE_NO_COMANDO)


def recusa_do_github(quebra):
    recusa = linha_inteira([quebra.erro.string, quebra.raiz, *ultimo_erro_do_comando(quebra)], RECUSA)
    if not recusa:
        return None
    motivos = ((causa, chave) for causa, chave, padrao in MOTIVOS_DA_RECUSA if re.search(padrao, recusa))
    return Diagnostico(*next(motivos), recusa[:200])


def erro_da_fabrica(textos):
    da_fabrica = r'^\s+File ".*?((?:scripts/fabrica|\.sandcastle)/(?:(?!test_)[\w-]+/)*(?!test_)[\w-]+\.py)"'
    arquivo = raiz = None
    encadeada, antes = False, []
    for indice, texto in enumerate(textos):
        if texto.startswith("Traceback ("):
            if not encadeada:
                arquivo = raiz = None
                antes = textos[max(indice - 5, 0) : indice]
            encadeada = False
        elif re.search(ENCADEADA, texto):
            encadeada = True
        elif achado := re.search(da_fabrica, texto):
            arquivo = achado[1]
        elif erro := re.search(EXCECAO, texto):
            raiz = raiz or texto
            if arquivo:
                return Quebra(arquivo, erro, raiz, antes)


def quebra_da_fabrica(_execucao, textos):
    if not (quebra := erro_da_fabrica(textos)):
        return None
    if rede := rede_na_raiz(quebra):
        return Diagnostico(PASSAGEIRA, "rede", rede)
    if recusa := recusa_do_github(quebra):
        return recusa
    return Diagnostico(DEFEITO, f"traceback: {quebra.arquivo}: {quebra.erro[1]}", quebra.erro.string.strip()[:200])


def passageira(_execucao, textos):
    if achar(textos, r"^\s*(error: )?AgentError: claude-code exited"):
        if prova := achar(textos, r"^│\s+You've hit your (\w+ )?limit"):
            return Diagnostico(PASSAGEIRA, "cota", prova)
    for chave, padrao in (
        ("maquina", r"^##\[error\]The (hosted )?runner (has received a shutdown signal|lost communication)"),
        ("rede", REDE_NO_GIT_OU_GH),
        ("conexao", r"^(Error|fatal|error|npm error)\b.*\b(ECONNRESET|ETIMEDOUT)\b"),
    ):
        if prova := achar(textos, padrao):
            return Diagnostico(PASSAGEIRA, chave, prova)


def sem_commit(execucao, textos):
    prova = achar(textos, r"^##\[error\]The agent finished without committing anything")
    if not prova and "Stop when nothing was fixed" in execucao.passos:
        prova = "o passo Stop when nothing was fixed falhou"
    if prova:
        return Diagnostico(SEM_COMMIT, motivo.chave(textos), prova)


PESSOA_ANTES_DO_AUTOMATICO = (
    decisao,
    interrompida,
    atrasado,
    defeito,
    conflito,
    reprovado,
    quebra_da_fabrica,
    passageira,
    sem_commit,
)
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


def ramo_em_dia(dados, gh):
    repo = rt.caminho_da_fabrica()
    try:
        na_hora = f"{repo}/commits?sha=main&per_page=1&until={dados['createdAt']}"
        principal = gh("api", na_hora, "--jq", ".[0].sha").strip()
        atras = gh("api", f"{repo}/compare/{dados['headSha']}...{principal}", "--jq", ".ahead_by")
    except subprocess.CalledProcessError:
        return False
    return atras.strip() == "0"


def avisos_dos_cancelados(jobs, gh):
    avisos = []
    for job in jobs:
        if job.get("conclusion") == "cancelled":
            try:
                lidos = gh("api", f"{rt.caminho_da_fabrica()}/check-runs/{job['databaseId']}/annotations")
            except subprocess.CalledProcessError:
                continue
            avisos += [item["message"] for item in json.loads(lidos)]
    return tuple(avisos)


def ler(numero, tentativa=None, gh=estado.gh, registro=None):
    alvo = ["run", "view", str(numero)] + (["--attempt", str(tentativa)] if tentativa else [])
    alvo += rt.alvo_da_fabrica()
    dados = json.loads(gh(*alvo, "--json", "event,headBranch,headSha,createdAt,conclusion,jobs,displayTitle"))
    passos = frozenset(
        passo["name"] for job in dados["jobs"] for passo in job["steps"] if passo["conclusion"] == "failure"
    )
    log = registro() if registro else gh(*alvo, "--log-failed") if dados["jobs"] else ""
    falta_variavel = re.search(r"Missing required env var|KeyError: '[A-Z]", log)
    avisos = avisos_dos_cancelados(dados["jobs"], gh)
    em_dia = bool(falta_variavel) and ramo_em_dia(dados, gh)
    pela_main = dados["event"] == "workflow_dispatch" and execucao_da_pr.lido(dados.get("displayTitle"))
    return Execucao(
        DA_PRINCIPAL if pela_main else dados["event"],
        dados["headBranch"],
        dados["conclusion"],
        passos,
        log,
        em_dia,
        avisos,
        dados["headSha"],
    )


def nasceu_em_conflito(cliente, pr, dados):
    if pr.get("mergeable") is not False and pr.get("mergeable_state") != "dirty":
        return None
    sem_nada = not dados["etiquetas"] and not laco.checks(cliente, dados["head"])
    chave = "nasceu-em-conflito" if sem_nada else "conflito"
    return Diagnostico(CONFLITO, chave, "a PR conflita com a principal")


def teto_atingido(cliente, pr, dados):
    reprovada = veredito_que_reprova(com_veredito(dados["registros"]), dados["head"])
    if not reprovada and entrada.clean(dados["registros"], dados["head"], dados["autor"]):
        return None
    pedido = "agent:implement" if reprovada else "agent:review"
    if motivo := entrada.teto_da_pr(cliente, pr, pedido, ""):
        return Diagnostico(TETO, "teto-de-rodadas", motivo)


def pronta_menos_o_registro(cliente, dados):
    head, registros = dados["head"], dados["registros"]
    if veredito_que_reprova(com_veredito(registros), head) or not entrada.clean(registros, head, dados["autor"]):
        return False
    estados = laco.situacoes(laco.checks(cliente, head))
    return all(estados[nome] == laco.VERDE for nome in laco.DO_CODIGO)


def o_que_nao_foi_provado(corpo):
    valores = valores_de([linha.texto for linha in linhas_que_valem(corpo)], "Falta provar")
    return "; ".join(valores) or "o corpo não diz o que falta provar"


def achado_de_revisao(cliente, pr, dados):
    if veredito_que_reprova(com_veredito(dados["registros"]), dados["head"]) == "FINDINGS":
        if aviso := travas.sem_robo(cliente, pr, dados):
            return Diagnostico(DECISAO, "robo-nao-conserta", aviso.motivo)
        return Diagnostico(REPROVADO, "achado-de-revisao", "a revisão deste commit diz FINDINGS")


def falta_o_sim(dados):
    registros, head = dados["registros"], dados["head"]
    proposta = Pr(dados["corpo"], head, registros=registros, sim_do_pedido=dados.get("sim_do_pedido"))
    motivo = veto(proposta, do_head_de(com_veredito(registros), head))
    return motivo if motivo and "Sim do dono" in motivo else None


def falta_para_mesclar(cliente, pr, dados):
    if not pronta_menos_o_registro(cliente, dados):
        return None
    corpo, head = dados["corpo"], dados["head"]
    proposta = Pr(corpo, head, prova=dados.get("prova"), herdado=dados.get("herdado"))
    if grave(dados["arquivos"]) and (falta := falta_da_prova_no_head(proposta)):
        return Diagnostico(SEM_REGISTRO, "falta-prova", falta)
    if falta_o_sim(dados):
        return Diagnostico(SEM_SIM, "sim-do-dono", o_que_nao_foi_provado(corpo))
    sem_parada = dict(dados, etiquetas=dados["etiquetas"] - paradas.PARADAS)
    ok, mensagem = decidir(pr_lida(sem_parada, cliente.repositorio, ".", exigir_historico=True))
    if not ok:
        return Diagnostico(SEM_REGISTRO, "registro-pendente", mensagem.splitlines()[0])


def pedido_no_corpo(dados):
    registros, head = dados["registros"], dados["head"]
    if not do_head_de(com_veredito(registros), head) or any(sim_registrado(r, head) for r in registros):
        return None
    corpo = [linha.texto for linha in linhas_que_valem(dados["corpo"])]
    if any(igual(valor, "sim") for valor in valores_de(corpo, "Exige pessoa")):
        return "o corpo da PR diz Exige pessoa: sim"


def espera_pessoa(dados, cliente=None, pr=None):
    if paradas.PESSOA in dados["etiquetas"]:
        return "a PR está com needs-a-human"
    registros, head, nomes = dados["registros"], dados["head"], dados.get("arquivos", ())
    if pergunta := laco.pergunta(dados):
        return pergunta
    if rigor.coberta(dados) or (cliente and travas.conserta_antes_do_sim(cliente, pr, dados)):
        return None
    return pedido_no_corpo(dados) or rigor.pede_pessoa(registros, head, nomes)


def parada_conhecida(cliente, pr, dados):
    if achado := nasceu_em_conflito(cliente, pr, dados):
        return achado
    if not dados["etiquetas"] & (laco.OCUPADA - paradas.PARADAS):
        for regra in (teto_atingido, achado_de_revisao, falta_para_mesclar):
            if achado := regra(cliente, pr, dados):
                return achado
    return Diagnostico(DESCONHECIDA, "desconhecida: parada da PR", "nenhuma das paradas conhecidas")


def diagnosticar_parada(cliente, numero):
    pr, dados = cliente.pedir("GET", f"pulls/{numero}"), ler_pr(cliente, numero)
    dados["sim_do_pedido"] = sim_no_pedido.julgar(cliente, numero, dados)
    achado = parada_conhecida(cliente, pr, dados)
    if achado.causa != SEM_SIM and (pedido := espera_pessoa(dados, cliente, pr)):
        return Diagnostico(DECISAO, "pergunta-na-pr", pedido)
    return achado


def main(argumentos, gh=estado.gh):
    for argumento in argumentos:
        primeiro, _, segundo = argumento.partition(":")
        if primeiro == "parada":
            nome, achado = argumento, diagnosticar_parada(Cliente(os.environ), int(segundo))
        else:
            nome = primeiro
            achado = diagnosticar(ler(int(primeiro), int(segundo) if segundo else None, gh))
        print(f"{nome} | {achado.causa} | {achado.destino} | {achado.chave} | {achado.evidencia}")


if __name__ == "__main__":
    saida_utf8.configurar()
    main(sys.argv[1:])
