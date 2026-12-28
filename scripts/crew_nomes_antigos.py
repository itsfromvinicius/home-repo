Fail = None
crew = None

LISTAS = ("antes", "autorizadas", "historico")
REVISAO = ("worker", "head", "at")


def atuais():
    slug_de = crew.module("crew_uma_revisao").repositorio
    nomes = {}
    for repo in crew.load("repos.json").values():
        atual = slug_de(repo.get("remote"))
        if atual:
            nomes.update({antigo.lower(): atual.lower() for antigo in repo.get("nomes_antigos", [])})
    return nomes


def slug_atual(slug):
    return atuais().get(slug.lower(), slug.lower())


def trocar(chave, nomes):
    slug, marca, numero = chave.rpartition("#")
    return nomes.get(slug, slug) + marca + numero


def chaves_atuais(chaves):
    nomes = atuais()
    return list(dict.fromkeys(trocar(chave, nomes) for chave in chaves))


def juntar(antiga, nova):
    junta = {**antiga, **{campo: valor for campo, valor in nova.items() if valor is not None}}
    for campo in LISTAS:
        itens = [*antiga.get(campo, []), *nova.get(campo, [])]
        if itens:
            junta[campo] = itens
    passos = nova.get("historico")
    if antiga.get("etapa") and passos and passos[0].get("antes") is None:
        junta["historico"][-len(passos)] = {**passos[0], "antes": antiga["etapa"]}
    if antiga.get("worker") and nova.get("worker") and antiga["worker"] != nova["worker"]:
        revisao = {campo: antiga.get(campo) for campo in REVISAO}
        junta["antes"] = [*antiga.get("antes", []), revisao, *nova.get("antes", [])]
    return junta


def livro_atual(livro):
    nomes = atuais()
    antigas = [chave for chave in livro if trocar(chave, nomes) != chave]
    novo = {chave: entrada for chave, entrada in livro.items() if chave not in antigas}
    for chave in antigas:
        atual = trocar(chave, nomes)
        novo[atual] = juntar(livro[chave], novo.get(atual, {}))
    return novo
