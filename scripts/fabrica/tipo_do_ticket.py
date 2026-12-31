PESQUISA = "agent:research"


def recusado(marcas, etapa):
    tipos = {nome for nome in marcas if nome.startswith("wayfinder:")}
    return etapa == PESQUISA and bool(tipos - {"wayfinder:research"})
