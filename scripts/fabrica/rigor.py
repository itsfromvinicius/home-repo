import re

from scripts.fabrica import porteiro
from scripts.freios.registro_da_pr import com_veredito, do_head_de, sim_registrado, textos_do_registro
from scripts.freios.registro_texto import igual, valores_de


def da_fabrica(nomes):
    return any(porteiro.reservado(nome, conserto=True) for nome in nomes)


def independente(registro, autor=""):
    textos = textos_do_registro(registro)
    quem = [re.sub(r"^(?:worker|o)\s+", "", nome.strip().lower()) for nome in valores_de(textos, "Revisor")]
    autores = {nome.strip().lower() for nome in (autor or "", *valores_de(textos, "Autor")) if nome}
    if valores_de(textos, "Sim do dono"):
        return False
    return not any(nome == "chief" or nome.startswith("agent-implement") or nome in autores for nome in quem)


def revisoes_independentes(registros, autor):
    for registro in registros:
        dele = getattr(registro, "revisao_do_dono", None)
        if not dele or not independente(registro, autor):
            continue
        for textos in do_head_de(com_veredito([registro]), dele):
            vereditos = set(valores_de(textos, "Veredito")) & {"CLEAN", "FINDINGS"}
            for revisor in valores_de(textos, "Revisor")[:1] if vereditos else ():
                yield revisor.lower(), dele, vereditos


def falta_independente(registros, nomes, head, autor):
    if not da_fabrica(nomes):
        return False
    revisoes = list(revisoes_independentes(registros, autor))
    acharam = {revisor for revisor, _, vereditos in revisoes if "FINDINGS" in vereditos}
    return not revisoes or revisoes[-1][1:] != (head, {"CLEAN"}) or revisoes[-1][0] in acharam


def pede_pessoa(registros, head):
    ditos = [
        valor
        for textos in do_head_de(com_veredito(registros), head)
        for valor in valores_de(textos, "Exige pessoa")
        if igual(valor, "sim") or igual(valor, "dúvida")
    ]
    if not ditos or any(sim_registrado(r, head) for r in registros):
        return None
    return f"o registro de revisão diz Exige pessoa: {ditos[-1]}"
