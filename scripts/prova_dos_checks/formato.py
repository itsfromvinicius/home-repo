import re

CHAVE = re.compile(r"([A-Za-z0-9_-]+):(?: +(.*?))? *")


class Inconclusivo(Exception):
    pass


def _sem_conteudo(linha):
    return not linha.strip() or linha.lstrip().startswith("#")


def campos(linhas, recuo):
    achados, atual = {}, None
    for linha in linhas:
        if atual and (not linha.strip() or len(linha) - len(linha.lstrip(" ")) > recuo):
            achados[atual][1].append(linha)
            continue
        if _sem_conteudo(linha):
            continue
        chave = CHAVE.fullmatch(linha[recuo:]) if linha.startswith(" " * recuo) else None
        if not chave or chave[1] in achados:
            raise Inconclusivo(f"linha em formato desconhecido ou chave repetida: {linha.strip()!r}")
        atual = chave[1]
        achados[atual] = (chave[2] or "", [])
    return achados


def mapa(campo, nome, recuo):
    valor, filhas = campo
    if valor:
        raise Inconclusivo(f"«{nome}» não está escrito como mapa em bloco")
    return campos(filhas, recuo)


def escalar(campo, nome):
    valor, filhas = campo
    if not valor or valor[0] in "\"'|>&*{" or " #" in valor or not all(map(_sem_conteudo, filhas)):
        raise Inconclusivo(f"«{nome}» não é um valor simples de uma linha")
    return valor


def lista(campo, nome):
    valor, filhas = campo
    if valor:
        dentro = re.fullmatch(r"\[([A-Za-z0-9_, -]+)\]", escalar(campo, nome))
        itens = dentro[1].split(",") if dentro else [valor]
    else:
        itens = [linha.strip().removeprefix("- ") for linha in filhas if not _sem_conteudo(linha)]
    itens = [item.strip() for item in itens]
    if not itens or not all(re.fullmatch(r"[A-Za-z0-9_-]+", item) for item in itens):
        raise Inconclusivo(f"«{nome}» não é uma lista simples de jobs")
    return itens


def passo_unico(campo):
    valor, filhas = campo
    uteis = [linha for linha in filhas if not _sem_conteudo(linha)]
    if valor or not uteis or not uteis[0].lstrip().startswith("- "):
        raise Inconclusivo("«steps» não é uma lista de passos")
    recuo = uteis[0].index("-")
    primeiro = filhas.index(uteis[0])
    linhas = [uteis[0].replace("- ", "  ", 1), *filhas[primeiro + 1 :]]
    if any(linha.startswith(" " * recuo + "-") for linha in linhas):
        raise Inconclusivo("o agregado tem mais de um passo")
    return campos(linhas, recuo + 2)


def bloco(campo, nome):
    valor, filhas = campo
    if valor not in ("|", "|-"):
        if valor.startswith("["):
            raise Inconclusivo(f"«{nome}» não é um texto")
        return escalar(campo, nome)
    uteis = [linha for linha in filhas if linha.strip()]
    if not uteis:
        raise Inconclusivo(f"«{nome}» está vazio")
    recuo = len(uteis[0]) - len(uteis[0].lstrip(" "))
    if any(linha[:recuo].strip() for linha in filhas):
        raise Inconclusivo(f"«{nome}» tem recuo desigual")
    return "\n".join(linha[recuo:] for linha in filhas).rstrip() + "\n"


def jobs(texto):
    topo = campos(texto.splitlines(), 0)
    estranhas = sorted(set(topo) - {"name", "run-name", "on", "permissions", "concurrency", "jobs"})
    if estranhas or "jobs" not in topo:
        raise Inconclusivo(f"chaves do topo que o controle não sabe julgar: {', '.join(estranhas) or 'jobs'}")
    return mapa(topo["jobs"], "jobs", 2)
