from typing import NamedTuple

from scripts.fabrica import diagnostico as d


class Decisao(NamedTuple):
    quem: str
    acao: str
    libera: str


VOLTA = "retirar `agent:blocked` depois disso; a Fábrica retoma do estado atual."
INVESTIGAR = Decisao(
    "chief",
    "Espere o diagnóstico automático, que reproduz a falha repetida e escolhe o destino. "
    "Se ele não vier em uma hora, leia o fim da execução e ache a causa.",
    VOLTA,
)
IMPEDIDA = Decisao("chief", "Resolva o impedimento escrito no motivo.", VOLTA)
DECISOES = {
    d.CONFLITO: Decisao("chief", "Ponha `agent:update-branch` ou resolva o conflito no ramo.", "o ramo sem conflito."),
    d.REPROVADO: Decisao(
        "chief", "Mande o erro do check para conserto no mesmo ramo.", "os checks verdes no commit novo."
    ),
    d.DEFEITO: Decisao(
        "chief",
        "Espere o diagnóstico automático, que reproduz o defeito da Fábrica; ele não é da PR. "
        "Se não vier em uma hora, abra a issue com esta chave.",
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
    d.DESCONHECIDA: Decisao(
        "chief",
        "Espere o diagnóstico automático, que compara os logs e acha a causa. "
        "Se não vier em uma hora, abra a execução.",
        VOLTA,
    ),
}


def escolher(achado, motivo):
    if motivo:
        return IMPEDIDA
    return INVESTIGAR if achado.travada else DECISOES[achado.causa]


def em_texto(motivo, decisao):
    nova = f"- Decisão nova: {' '.join(decisao.acao.split())}\n" if decisao.quem == "dono" else ""
    return (
        f"- Motivo: {motivo}\n- Quem resolve: {decisao.quem}\n"
        f"- Próxima ação: {decisao.acao}\n{nova}- O que libera: {decisao.libera}"
    )
