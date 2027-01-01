import itertools

EXIGIDOS = ("regras", "testes", "navegador", "robo")
SELECAO = "selecao"
SELECIONAVEIS = ("navegador", "robo")
RESULTADOS = ("success", "failure", "cancelled", "skipped", "")
DECISOES = ("sim", "nao", "")
COMPLETAS = (("success", "sim", "sim"), ("success", "nao", "nao"))


def _dos_jobs():
    chaves = [f"{nome}.result" for nome in EXIGIDOS]
    return [dict(zip(chaves, c, strict=True)) for c in itertools.product(RESULTADOS, repeat=len(chaves))]


def gerar(com_selecao):
    dos_jobs = _dos_jobs()
    if not com_selecao:
        return dos_jobs
    chaves = (f"{SELECAO}.result", *(f"{SELECAO}.outputs.{nome}" for nome in SELECIONAVEIS))
    sem_outra_falha = [c for c in dos_jobs if c["regras.result"] == c["testes.result"] == "success"]
    return [
        cenario | dict(zip(chaves, selecao, strict=True))
        for selecao in itertools.product(RESULTADOS, DECISOES, DECISOES)
        for cenario in (dos_jobs if selecao in COMPLETAS else sem_outra_falha)
    ]


def deve_passar(cenario):
    def passou(nome):
        dispensado = (
            nome in SELECIONAVEIS
            and cenario.get(f"{SELECAO}.result") == "success"
            and cenario.get(f"{SELECAO}.outputs.{nome}") == "nao"
        )
        return cenario[f"{nome}.result"] in (("success", "skipped") if dispensado else ("success",))

    return all(map(passou, EXIGIDOS))


def descrever(cenario):
    return ", ".join(f"{chave.removesuffix('.result')}={valor or 'ausente'}" for chave, valor in cenario.items())
