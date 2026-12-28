from scripts.fabrica.medicao import numero


def em_minutos(valor):
    return numero(valor) if valor is None else f"{numero(valor)} min"


def tempo(nome, um):
    return (
        f"  {nome}: p50 {em_minutos(um['p50_min'])}, p90 {em_minutos(um['p90_min'])} "
        f"({um['medidos']} medidos, {um['censurados']} censurados, {um['sem_dado']} sem dado)"
    )


def lista(numeros):
    return ", ".join(f"#{n}" for n in numeros) or "nenhuma"


def volta(um):
    if um["completa"]:
        return str(um["vistas"])
    return f"pelo menos {um['vistas']} (fonte incompleta)" if um["vistas"] else "sem dado"


def topo(medida):
    universo = medida["universo"]
    linhas = [
        f"Ciclo observado até {medida['observado_ate']}",
        f"Universo: {universo['issues']} issues, {universo['prs']} PRs, {universo['execucoes']} execuções, "
        f"{universo['eventos']} eventos ({universo['repetidos']} repetidos e "
        f"{universo['depois_do_corte']} depois do corte ficaram de fora)",
        "Tempos (PR→merge conta cada PR uma vez):",
        *(tempo(nome, um) for nome, um in medida["tempos"].items()),
        "Etapas:",
        *(f"{tempo(nome, um)}, {um['falhas']} falhas" for nome, um in medida["etapas"].items()),
        "Esperas entre etapas:",
    ]
    return linhas + ([tempo(nome, um) for nome, um in medida["esperas"].items()] or ["  sem dado"])


def texto(medida):
    devolvida, parado = medida["devolucao"], medida["sem_avanco"]
    taxa = "sem dado" if devolvida["taxa"] is None else f"{numero(devolvida['taxa'] * 100)}%"
    linhas = topo(medida) + [
        f"Devolução: {taxa} ({devolvida['devolvidas']} de {devolvida['encerradas']} PRs encerradas; "
        f"{devolvida['abertas_censuradas']} abertas censuradas, {devolvida['abertas_ja_devolvidas']} já devolvidas; "
        f"{devolvida['devolucoes']} devoluções)",
        f"Aberto sem avanço há mais de {parado['prazo_h']} h: issues {lista(parado['issues'])}; "
        f"PRs {lista(parado['prs'])}",
        f"Reabertura: {volta(medida['voltas']['reabertura'])}",
        f"Reversão: {volta(medida['voltas']['reversao'])}",
        "Intenção:",
    ]
    for um in medida["intencao"]:
        motivo = f" ({um['motivo']})" if um["motivo"] else ""
        linhas.append(f"  #{um['issue']}: {um['estado']}{motivo}")
    linhas.append("Lacunas de medição, da que atinge mais casos para a que atinge menos:")
    linhas += [f"  {um['casos']}: {um['lacuna']} (afeta {um['afeta']})" for um in medida["lacunas"]] or ["  nenhuma"]
    return "\n".join(linhas)
