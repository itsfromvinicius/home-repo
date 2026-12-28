import hashlib
import json
from enum import Enum
from typing import NamedTuple, Optional

from scripts.fabrica import laco

NADA, ESPERAR, RECUPERAR, CHIEF, DONO = "nada", "esperar", "recuperar", "chief", "dono"
ACHADOS = "FINDINGS"


class Motivo(Enum):
    DEPENDENCIA = "dependencia"
    FALHA_HERDADA = "falha herdada"
    CHECK_VERMELHO = "check vermelho"
    REGISTRO_VELHO = "registro velho"
    REVISAO = "revisao pendente"
    CARTAO_INCOMPLETO = "cartao incompleto"
    ESCOLHA = "escolha do dono"
    DECISAO_TECNICA = "decisao tecnica"
    AMBIGUO = "contexto ambiguo"


class Execucao(Enum):
    NENHUMA = "nenhuma"
    ATIVA = "ativa"
    ENCERRADA = "encerrada"


class Trava(Enum):
    ACESSO = "acesso"
    GASTO = "gasto novo"
    PUBLICACAO = "publicacao"
    IRREVERSIVEL = "irreversivel"


class Dependencia(NamedTuple):
    numero: str
    aberta: bool


class Caso(NamedTuple):
    caso: str
    motivo: Motivo
    versao: str = ""
    evidencia: tuple = ()
    dependencias: tuple = ()
    travas: frozenset = frozenset()
    execucao: Optional[Execucao] = None
    parecer: Optional[str] = None
    autorizado: bool = False
    reservado: bool = False
    impedido: bool = False
    voltas: int = 0
    raiz: str = ""
    assinatura: str = ""
    documentada: bool = False
    reversivel: bool = False


class Saida(NamedTuple):
    tipo: str
    motivo: str
    acao: Optional[str] = None
    retomar_quando: Optional[str] = None


class Encaminhamento(NamedTuple):
    saida: Saida
    chave: str
    casos: tuple


def esperar(motivo, condicao):
    return Saida(ESPERAR, motivo, retomar_quando=condicao)


def recuperar(caso, acao, motivo):
    if caso.execucao is Execucao.ATIVA:
        return esperar("há execução ativa", "a execução terminar")
    if caso.execucao is None:
        return Saida(NADA, "não se sabe se há execução")
    if caso.reservado:
        return Saida(CHIEF, f"caminho reservado, tratamento manual: {motivo}")
    if not caso.autorizado:
        return Saida(NADA, "sem autorização registrada para agir")
    if caso.voltas >= laco.VOLTAS:
        return Saida(CHIEF, f"o teto de {laco.VOLTAS} voltas acabou: {motivo}")
    return Saida(RECUPERAR, motivo, acao=acao)


def do_parecer(caso):
    if caso.parecer == laco.LIMPO:
        return Saida(NADA, "este commit já tem parecer CLEAN")
    if caso.parecer == ACHADOS:
        return recuperar(caso, laco.CORRIGIR, "o parecer deste commit pediu consertos")
    return Saida(NADA, "parecer desconhecido")


def da_revisao(caso):
    if caso.execucao is Execucao.ATIVA:
        return esperar("a revisão está rodando", "a execução terminar")
    if caso.execucao is None:
        return Saida(NADA, "não se sabe se o revisor rodou")
    if caso.impedido:
        return Saida(CHIEF, "a revisão está impedida")
    if caso.reservado:
        return Saida(CHIEF, "caminho reservado, o tratamento é manual")
    if caso.parecer is not None:
        return do_parecer(caso)
    if caso.execucao is Execucao.ENCERRADA:
        return Saida(CHIEF, "o revisor terminou sem parecer verificável")
    return recuperar(caso, laco.REVISAR, "o revisor não rodou neste commit")


def da_dependencia(caso):
    return Saida(NADA, "sem dependência aberta; a fila retoma sozinha")


def da_falha_herdada(caso):
    if not any(uma.numero == caso.raiz for uma in caso.dependencias):
        return Saida(NADA, "não se sabe o estado da causa herdada")
    return recuperar(caso, laco.CORRIGIR, f"a causa {caso.raiz} fechou e a falha precisa sair desta PR")


def do_check_vermelho(caso):
    return recuperar(caso, laco.CORRIGIR, "check vermelho neste commit")


def do_registro_velho(caso):
    if caso.parecer != laco.LIMPO:
        return Saida(NADA, "sem CLEAN neste commit, o registro não se reexecuta")
    return recuperar(caso, laco.REEXECUTAR, "o Registro da PR é de antes da aprovação")


def do_cartao(caso):
    return Saida(CHIEF, "cartão incompleto não libera a mescla")


def da_escolha(caso):
    if not (caso.raiz and caso.assinatura):
        return Saida(NADA, "a escolha não diz de qual issue e versão é")
    return Saida(DONO, f"a escolha de {caso.raiz} é do dono")


def da_decisao_tecnica(caso):
    if caso.documentada and caso.reversivel:
        return Saida(NADA, "vale a decisão documentada, que é reversível")
    return Saida(CHIEF, "decisão técnica sem registro ou sem volta comprovada")


def do_ambiguo(caso):
    return Saida(CHIEF, "o contexto é ambíguo")


REGRAS = {
    Motivo.DEPENDENCIA: da_dependencia,
    Motivo.FALHA_HERDADA: da_falha_herdada,
    Motivo.CHECK_VERMELHO: do_check_vermelho,
    Motivo.REGISTRO_VELHO: do_registro_velho,
    Motivo.REVISAO: da_revisao,
    Motivo.CARTAO_INCOMPLETO: do_cartao,
    Motivo.ESCOLHA: da_escolha,
    Motivo.DECISAO_TECNICA: da_decisao_tecnica,
    Motivo.AMBIGUO: do_ambiguo,
}


def abertas(caso):
    return sorted({uma.numero for uma in caso.dependencias if uma.aberta})


def classificar(caso):
    if not (caso.caso and caso.versao and any(caso.evidencia)) or caso.motivo not in REGRAS:
        return Saida(NADA, "sem evidência para agir")
    esperadas = abertas(caso)
    if esperadas:
        nomes = ", ".join(esperadas)
        return esperar(f"depende de {nomes}", f"fechar {nomes}")
    if caso.travas:
        nomes = ", ".join(sorted(trava.value for trava in caso.travas))
        return Saida(DONO, f"só o dono autoriza: {nomes}")
    return REGRAS[caso.motivo](caso)


def tem_raiz_comum(caso, saida):
    if not (caso.raiz and caso.assinatura):
        return False
    if caso.motivo is Motivo.ESCOLHA:
        return saida.tipo == DONO
    return caso.motivo is Motivo.FALHA_HERDADA and abertas(caso) == [caso.raiz]


def chave(caso, saida):
    travas = sorted(trava.value for trava in caso.travas)
    if tem_raiz_comum(caso, saida):
        identidade = [caso.raiz, caso.assinatura]
    else:
        execucao = caso.execucao.value if caso.execucao else None
        identidade = [
            caso.caso,
            caso.versao,
            sorted(caso.evidencia),
            abertas(caso),
            execucao,
            caso.parecer,
            caso.voltas,
        ]
    partes = [saida.tipo, saida.acao, saida.motivo, caso.motivo.value, travas, identidade]
    return hashlib.sha256(json.dumps(partes).encode()).hexdigest()[:16]


def varrer(casos, vistas=frozenset()):
    novos = {}
    for caso in casos:
        saida = classificar(caso)
        if saida.tipo == NADA:
            continue
        marca = chave(caso, saida)
        if marca in vistas:
            continue
        antes = novos.get(marca, Encaminhamento(saida, marca, ()))
        novos[marca] = antes._replace(casos=(*antes.casos, caso.caso))
    return list(novos.values())
