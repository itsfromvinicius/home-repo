SEM_ANEXAR = "\uff20"


def limpar(texto):
    return texto.replace("@", SEM_ANEXAR)


def voltar(texto):
    return texto.replace(SEM_ANEXAR, "@")
