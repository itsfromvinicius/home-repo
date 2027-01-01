from typing import NamedTuple

from scripts.fabrica import diagnostico as d


class Decisao(NamedTuple):
    quem: str
    acao: str
    libera: str


VOLTA = "retirar `agent:blocked` depois disso; a Fábrica retoma do estado atual."
ACABOU = Decisao("chief", "Abra a execução e resolva a causa: a tentativa automática já foi usada.", VOLTA)
IMPEDIDA = Decisao("chief", "Resolva o impedimento escrito no motivo.", VOLTA)
DECISOES = {
    d.CONFLITO: Decisao("chief", "Ponha `agent:update-branch` ou resolva o conflito no ramo.", "o ramo sem conflito."),
    d.REPROVADO: Decisao(
        "chief", "Mande o erro do check para conserto no mesmo ramo.", "os checks verdes no commit novo."
    ),
    d.DEFEITO: Decisao(
        "chief",
        "Abra ou reaproveite a issue da Fábrica com esta chave; o defeito não é da PR.",
        "a correção na main; depois, retirar `agent:blocked`.",
    ),
    d.DECISAO: Decisao(
        "dono", "Decida se a mudança protegida entra; o chief leva a pergunta.", "a resposta registrada."
    ),
    d.TETO: Decisao(
        "chief", "Leia o último parecer e conserte à mão, sem nova rodada do robô.", "CLEAN independente na ponta."
    ),
    d.SEM_REGISTRO: Decisao("chief", "Registre a revisão ou a prova que falta.", "o registro completo neste commit."),
    d.SEM_SIM: Decisao(
        "dono", "Responda se autoriza esta mudança; o chief leva a pergunta.", "`Sim do dono` no registro."
    ),
    d.SEM_COMMIT: Decisao(
        "chief",
        "Espere o diagnóstico automático. Se ele não vier em uma hora, leia o fim da execução e escolha: "
        "refazer com instrução nova, fechar por já estar resolvido ou perguntar.",
        VOLTA,
    ),
    d.CANCELADA: Decisao("chief", "Confira quem ou o que cancelou antes de pedir de novo.", VOLTA),
    d.DESCONHECIDA: Decisao("chief", "Abra a execução, ache a causa e registre-a numa issue da Fábrica.", VOLTA),
}


def escolher(achado, motivo):
    if motivo:
        return IMPEDIDA
    return ACABOU if achado.travada else DECISOES[achado.causa]


def em_texto(motivo, decisao):
    return (
        f"- Motivo: {motivo}\n- Quem resolve: {decisao.quem}\n"
        f"- Próxima ação: {decisao.acao}\n- O que libera: {decisao.libera}"
    )
