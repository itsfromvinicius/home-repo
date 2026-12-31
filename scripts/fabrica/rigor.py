from scripts.fabrica import porteiro
from scripts.freios.registro_da_pr import com_veredito, do_head_de, sim_registrado
from scripts.freios.registro_texto import igual, valores_de

REVISORES = 2


def da_fabrica(nomes):
    return any(porteiro.reservado(nome, conserto=True) for nome in nomes)


def falta_da_segunda(registros, nomes, head):
    if not da_fabrica(nomes):
        return False
    oficiais = [r for r in registros if getattr(r, "revisao_do_dono", None) == head]
    revisores = {
        revisor.lower()
        for textos in do_head_de(com_veredito(oficiais), head)
        if "CLEAN" in valores_de(textos, "Veredito")
        for revisor in valores_de(textos, "Revisor")
    }
    return len(revisores) < REVISORES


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
