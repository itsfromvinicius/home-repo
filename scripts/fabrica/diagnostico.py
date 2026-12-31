import re
from typing import NamedTuple

REPETIR = "repetir"
ATUALIZAR = "atualizar o ramo"
CONSERTAR = "pedir conserto"
ISSUE = "abrir ou reaproveitar issue"
PERGUNTAR = "perguntar"
CHIEF = "avisar o chief"
AUTOMATICOS = (REPETIR, ATUALIZAR, CONSERTAR)
POR_COMMIT = 1
POR_PR = {"passageira": 3, "ramo velho": 1, "conflito": 2, "reprovação": 2}

DO_DONO = (
    ("segredo", r"Missing FACTORY_PAT|Missing required env var: \w*(TOKEN|KEY|PAT|SECRET)\b"),
    ("segredo", r"\(o valor não é mostrado\)|^(remote|fatal): .*(Permission denied|returned error: 40[13])"),
    ("gasto", r"credit balance is too low|spending limit"),
    ("regra", r"agent changed \.github|review of a protected file only reads"),
)
SO_LEITURA = r"^(error|fatal|OSError|PermissionError)\b.*(Read-only file system|unable to unlink old)|^.*\bEROFS\b"
VARIAVEL = r"^Missing required env var: (\w+)$"
CONFLITO = r"^(CONFLICT \(|Automatic merge failed)"
REPROVADO = r"^FAILED \((failures|errors)="
TESTE = r"^(?:FAIL|ERROR): (\w+) \(([\w.]+)\)"
ARQUIVO_DA_FABRICA = r'^\s+File ".*?((?:scripts/fabrica|\.sandcastle)/(?:(?!test_)[\w-]+/)*(?!test_)[\w-]+\.py)"'
EXCECAO = r"^((?:\w+\.)*\w*(?:Error|Exception))\b"
PASSAGEIRAS = (
    ("runner", r"^The (hosted runner lost communication|runner has received a shutdown signal)"),
    ("ECONNRESET", r"^(Error|fatal|error|npm error)\b.*\bECONNRESET\b"),
    ("ETIMEDOUT", r"^(Error|fatal|error|npm error)\b.*\bETIMEDOUT\b"),
    ("DNS", r"^(fatal|error|curl)\b.*Could not resolve host"),
    ("HTTP 5xx", r"^(HTTP |API Error: |error: .*returned error: )(502|503|529)\b"),
    ("sobrecarga", r"^(API Error: .*)?overloaded_error"),
    ("cota", r"^(You've hit your (session|weekly|usage) limit|API Error: 429\b)"),
)


class Falha(NamedTuple):
    execucao: str
    pr: str
    head: str
    log: str
    atras: bool | None = None
    maquina_caiu: bool = False
    parecer: str = ""
    mutacao_reprovada: bool = False
    vermelho_na_principal: bool = False
    pede_dono: bool = False
    sem_pr: bool = False


class Parada(NamedTuple):
    causa: str
    destino: str
    assinatura: str
    pr: str = ""
    head: str = ""


def linhas(log):
    ditas, no_eco = [], False
    for crua in log.splitlines():
        linha = re.sub(r"\x1b\[[0-9;]*m", "", crua.split("\t", 2)[-1])
        linha = re.sub(r"^\ufeff?\d{4}-\d\d-\d\dT[\d:.]+Z ?", "", linha)
        if linha.startswith("##[group]"):
            no_eco = True
        elif linha.startswith("##[endgroup]"):
            no_eco = False
        elif not no_eco:
            ditas.append(re.sub(r"^(##\[error\]|::error::)", "", linha))
    return ditas


def achar(padrao, ditas):
    return next((achado for linha in ditas if (achado := re.search(padrao, linha))), None)


def do_dono(falha, ditas):
    if falha.pede_dono:
        return "dono", PERGUNTAR, "pergunta aberta na PR"
    for tipo, padrao in DO_DONO:
        if achar(padrao, ditas):
            return "dono", PERGUNTAR, tipo
    return None


def do_ramo(falha, ditas):
    if achar(SO_LEITURA, ditas):
        return "defeito da Fábrica", ISSUE, "pasta só para leitura"
    if variavel := achar(VARIAVEL, ditas):
        nome = f"variável {variavel[1]}"
        if falha.atras is None:
            return "desconhecida", CHIEF, nome
        return ("ramo velho", ATUALIZAR, nome) if falha.atras else ("defeito da Fábrica", ISSUE, nome)
    if achar(CONFLITO, ditas):
        return "conflito", ATUALIZAR, "conflito com a principal"
    return None


def reprovacao(falha, ditas):
    teste = achar(TESTE, ditas)
    if teste or achar(REPROVADO, ditas):
        nome = f"teste {teste[2]} {teste[1]}" if teste else "teste"
    elif falha.parecer == "FINDINGS":
        nome = "achado de revisão"
    elif falha.mutacao_reprovada:
        nome = "mutação"
    else:
        return None
    if falha.vermelho_na_principal:
        return "defeito da Fábrica", ISSUE, f"na principal: {nome}"
    return ("desconhecida", CHIEF, nome) if falha.sem_pr else ("reprovação", CONSERTAR, nome)


def quebra_da_fabrica(ditas):
    arquivo = None
    for linha in ditas:
        if achado := re.search(ARQUIVO_DA_FABRICA, linha):
            arquivo = achado[1]
        elif arquivo and (erro := re.search(EXCECAO, linha)):
            return "defeito da Fábrica", ISSUE, f"traceback:{arquivo}:{erro[1]}"
    return None


def passageira(falha, ditas):
    if falha.maquina_caiu:
        return "passageira", REPETIR, "máquina"
    for nome, padrao in PASSAGEIRAS:
        if achar(padrao, ditas):
            return "passageira", REPETIR, nome
    return None


def classificar(falha):
    ditas = linhas(falha.log)
    return (
        do_dono(falha, ditas)
        or do_ramo(falha, ditas)
        or reprovacao(falha, ditas)
        or quebra_da_fabrica(ditas)
        or passageira(falha, ditas)
        or ("desconhecida", CHIEF, "sem padrão conhecido")
    )


def travada(parada, historico):
    antes = [p for p in historico if p.pr == parada.pr]
    if antes and antes[-1].assinatura == parada.assinatura:
        return True
    tentadas = [p for p in antes if p.causa == parada.causa and p.destino in AUTOMATICOS]
    no_commit = sum(p.head == parada.head for p in tentadas)
    return no_commit >= POR_COMMIT or len(tentadas) >= POR_PR[parada.causa]


def diagnosticar(falha, historico=()):
    parada = Parada(*classificar(falha), falha.pr, falha.head)
    if parada.destino in AUTOMATICOS and travada(parada, historico):
        return parada._replace(destino=CHIEF)
    return parada


def em_ordem(falhas):
    historico = []
    for falha in falhas:
        historico.append(diagnosticar(falha, historico))
    return historico


def marca(parada):
    return f"<!-- fabrica:defeito {parada.assinatura} -->"


def issue_do_defeito(parada, issues):
    return next((i["number"] for i in issues if marca(parada) in (i.get("body") or "")), None)
