from typing import NamedTuple, Optional

VOLTAS = 3
ESPERAR, REVISAR, CORRIGIR, REEXECUTAR, JUNTAR, PESSOA = (
    "esperar",
    "revisar",
    "corrigir",
    "reexecutar",
    "juntar",
    "pessoa",
)
RODANDO, VERDE, VERMELHO, PARADO = "rodando", "verde", "vermelho", "parado"
LIMPO = "CLEAN"
REGISTRO = "Registro da PR"
DO_CODIGO = ("Freios", "Auditoria de dependências")
OCUPADA = {"agent:review", "agent:implement", "agent:in-progress", "agent:blocked", "needs-a-human"}


class Estado(NamedTuple):
    etiquetas: frozenset
    checks: dict
    veredito: Optional[str] = None
    revisoes: int = 1
    consertos: int = 0
    preso: Optional[str] = None
    risco_ou_porta: Optional[str] = None
    falta_no_registro: Optional[str] = None
    registros_velhos: tuple = ()
    armada: bool = False
    corpo: str = ""


class Passo(NamedTuple):
    acao: str
    motivo: str = ""


def situacao(check):
    if check["status"] != "completed":
        return RODANDO
    return {"success": VERDE, "failure": VERMELHO}.get(check["conclusion"], PARADO)


def ultimo(checks, nome):
    do_nome = [check for check in checks if check["name"] == nome]
    return situacao(max(do_nome, key=lambda check: check["started_at"] or "")) if do_nome else RODANDO


def situacoes(checks):
    return {nome: ultimo(checks, nome) for nome in (*DO_CODIGO, REGISTRO)}


def registros_velhos(checks):
    return tuple(c for c in checks if c["name"] == REGISTRO and situacao(c) in (VERMELHO, PARADO))


def com_teto(gastas, acao, motivo):
    if gastas >= VOLTAS:
        return Passo(PESSOA, f"o teto de {VOLTAS} voltas acabou, e ainda falta resolver: {motivo}")
    return Passo(acao, motivo)


def conserto(estado, motivo):
    return com_teto(max(estado.revisoes - 1, estado.consertos), CORRIGIR, motivo)


def do_codigo(estado):
    por = {nome: estado.checks[nome] for nome in DO_CODIGO}
    if RODANDO in por.values():
        return Passo(ESPERAR, "os checks deste commit ainda rodam")
    vermelhos = [nome for nome, como in por.items() if como == VERMELHO]
    if vermelhos:
        return conserto(estado, f"check vermelho em {', '.join(vermelhos)}")
    parados = [nome for nome, como in por.items() if como == PARADO]
    return Passo(PESSOA, f"check sem resultado em {', '.join(parados)}") if parados else None


def aprovada(estado):
    motivo = estado.risco_ou_porta or estado.falta_no_registro
    if motivo:
        return Passo(PESSOA, motivo)
    if estado.checks[REGISTRO] == RODANDO:
        return Passo(ESPERAR, "o Registro da PR ainda roda")
    if estado.registros_velhos:
        return Passo(REEXECUTAR, "há Registro da PR vermelho de antes da aprovação")
    if estado.checks[REGISTRO] != VERDE:
        return Passo(PESSOA, "o Registro não passou")
    return Passo(JUNTAR, "aprovada, com os três checks verdes")


def pode_seguir_armada(estado, passo):
    return estado.veredito == LIMPO and not estado.etiquetas & OCUPADA and passo.acao == JUNTAR


def decidir(estado):
    if estado.etiquetas & OCUPADA:
        return Passo(ESPERAR, "outro passo da Fábrica está com a PR, ou ela espera uma pessoa")
    if estado.preso:
        return Passo(PESSOA, estado.preso)
    codigo = do_codigo(estado)
    if codigo:
        return codigo
    if estado.veredito is None:
        return com_teto(estado.revisoes - 1, REVISAR, "este commit ainda não tem revisão")
    if estado.veredito != LIMPO:
        return conserto(estado, "a revisão pediu mudanças")
    return aprovada(estado)
