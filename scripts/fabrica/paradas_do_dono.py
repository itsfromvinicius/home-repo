import re

from scripts import crew
from scripts.fabrica import atualiza_falha, espera_fluxo, espera_sim, estado, laco, pergunta_do_dono
from scripts.freios import github_api
from scripts.freios.registro_texto import linhas_do_corpo, trecho_da_secao, valores_de

SIM, NAO = "Pode entrar", "Não entra"
PROTOTIPO = "wayfinder:prototype"
MUDA_FLUXO = re.compile(r"^- Quer mudar: (.{1,600})$", re.M)
PROIBIDO = re.compile(r"\b(gast|dinheiro|pag(ar|o|amento)|public|senha|segredo|token|credencia|permiss)", re.I)
SIM_REGISTRADO = "o sim deste commit já está registrado e a etiqueta continua"
POR_PAGINA = 100


def paradas(cliente):
    achadas, pagina = [], 1
    while True:
        lote = cliente.pedir("GET", f"issues?state=open&labels={estado.PESSOA}&per_page={POR_PAGINA}&page={pagina}")
        achadas.extend(lote)
        if len(lote) < POR_PAGINA:
            return achadas
        pagina += 1


def confiaveis(comentarios):
    return [
        um
        for um in comentarios
        if (um.get("user") or {}).get("login") == espera_sim.BOT
        or um.get("author_association") in espera_fluxo.COM_ESCRITA
    ]


def etiquetas(item):
    return {um["name"] for um in item["labels"]}


def foi_publicado(cliente, numero, sha):
    comentarios = confiaveis(cliente.todas(f"issues/{numero}/comments"))
    return any((um["body"] or "").startswith(espera_fluxo.PUBLICADO.format(sha)) for um in comentarios)


def sim_ou_nao(efeito, **campos):
    opcoes = [dict(nome=SIM, aprova=True), dict(nome=NAO, nada=True)]
    return dict(campos, opcoes=opcoes, tipo="merge", efeito=efeito)


def do_fluxo(cliente, pendencia, comentarios):
    corpo = next(um["body"] for um in reversed(comentarios) if pendencia.sha in (um["body"] or ""))
    mudados = MUDA_FLUXO.search(corpo)
    if not mudados:
        return "o pedido de publicar não diz o que muda"
    numero = pendencia.numero
    ficha = sim_ou_nao(
        f"publicar o commit {pendencia.sha[:7]} de #{numero}",
        titulo=f"Publicar a mudança de fluxo de #{numero}?",
        saber=f"O robô quer mudar: {mudados[1]}",
        se_errar="Dá para reverter o commit; a mescla pede outro sim.",
        recomendada=SIM,
        motivo="o trabalho está guardado e espera",
    )
    return dict(caso="fluxo", sha=pendencia.sha, chave=f"fluxo:{numero}:{pendencia.sha}", ficha=ficha)


def cartao_para_decidir(corpo):
    linhas = [um.texto for um in trecho_da_secao(linhas_do_corpo(corpo), "Para decidir")]
    nomes = ("Muda", "Blast Radius", "Desfazer", "Recomendo")
    return {nome: (valores_de(linhas, nome) or [""])[0].strip("* ") for nome in nomes}


def da_mescla(cliente, numero):
    dados = github_api.ler_pr(cliente, numero)
    if laco.pergunta(dados):
        return "a revisão pede mais que o sim de mesclar"
    sim = crew.module("crew_sim")
    try:
        sim.parecer_que_aprova(dados)
    except sim.Recusa:
        return "o commit atual não tem parecer que aprove"
    if sim.sim_no_head(dados):
        return SIM_REGISTRADO
    cartao, head = cartao_para_decidir(dados["corpo"]), dados["head"]
    if not all(cartao[nome] for nome in ("Muda", "Blast Radius", "Desfazer")):
        return "a PR não tem o cartão Para decidir completo"
    contra = cartao["Recomendo"].casefold().startswith(("não", "nao"))
    ficha = sim_ou_nao(
        f"entrar o commit {head[:7]} da PR #{numero}",
        titulo=f"A PR #{numero} pode entrar?",
        saber=f"Muda: {cartao['Muda']} Risco: {cartao['Blast Radius']}",
        se_errar=cartao["Desfazer"],
        recomendada=NAO if contra else SIM,
        motivo=" ".join((cartao["Recomendo"] or "a revisão aprovou este commit").split()[:8]),
    )
    return dict(caso="merge", sha=head, chave=f"merge:{numero}:{head}", ficha=ficha)


def do_bloco(comentarios, prefixo=""):
    for um in reversed(comentarios):
        corpo = um["body"] or ""
        if corpo.startswith(prefixo) and (prefixo or "<!-- fabrica:decisao" in corpo):
            return um["id"], pergunta_do_dono.ler(corpo)
    return None, None


def ficha_do_bloco(bloco):
    if not bloco:
        return "a pergunta veio sem bloco válido"
    if PROIBIDO.search(" ".join([bloco["pergunta"], *bloco["opcoes"]])):
        return "gasto, publicação, senha ou permissão não passa pela tela"
    opcoes = [dict(nome=nome) for nome in bloco["opcoes"]]
    return dict({campo: bloco[campo] for campo in pergunta_do_dono.CAMPOS}, titulo=bloco["pergunta"], opcoes=opcoes)


def de_produto(cliente, numero, comentarios):
    ident, bloco = do_bloco(comentarios, atualiza_falha.PERGUNTA)
    ficha = ficha_do_bloco(bloco)
    if isinstance(ficha, str):
        return ficha
    head = cliente.pedir("GET", f"pulls/{numero}")["head"]["sha"]
    return dict(caso="produto", sha=head, chave=f"produto:{numero}:{ident}:{head}", ficha=ficha)


def do_prototipo(cliente, numero, comentarios):
    ident, bloco = do_bloco(comentarios)
    ficha = ficha_do_bloco(bloco)
    if isinstance(ficha, str):
        return ficha
    link = f"https://github.com/{cliente.repositorio}/blob/etapa/{numero}/prototipo.html"
    return dict(caso="prototipo", sha="", chave=f"prototipo:{numero}:{ident}", ficha=dict(ficha, link=link))


def classificar(cliente, item):
    numero = item["number"]
    comentarios = confiaveis(cliente.todas(f"issues/{numero}/comments"))
    if pendencia := espera_fluxo.esperando(cliente, numero):
        return do_fluxo(cliente, pendencia, comentarios)
    if "pull_request" in item:
        eventos = cliente.todas(f"issues/{numero}/events")
        achada = espera_sim.posta_pela_fabrica(etiquetas(item), comentarios, eventos)
        if achada and achada[3] == espera_sim.RESPOSTA:
            return de_produto(cliente, numero, comentarios)
        if achada:
            return da_mescla(cliente, numero)
    if PROTOTIPO in etiquetas(item):
        return do_prototipo(cliente, numero, comentarios)
    return "parada sem pergunta que a tela entenda"
