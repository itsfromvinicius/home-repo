import os

TETO_DO_DIA = 8


def do_dia():
    return int(os.environ.get("CREW_DECISOES_TETO") or TETO_DO_DIA)


def repartir(dentro, respondidas_hoje, vence_hoje):
    vagas = max(0, do_dia() - respondidas_hoje)
    mostrar, guardadas = [], []
    for posicao, d in enumerate(dentro):
        passa = posicao < vagas or d.get("destrava") or d.get("reaberta_at") or vence_hoje(d)
        (mostrar if passa else guardadas).append(d)
    return mostrar, guardadas
