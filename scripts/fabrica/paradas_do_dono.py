import base64
import re

from scripts import crew
from scripts.fabrica import atualiza_falha, espera_fluxo, espera_sim, estado, laco, pergunta_do_dono, rigor
from scripts.freios import github_api, sim_no_pedido
from scripts.freios.registro_da_pr import com_veredito, do_head_de

SIM, NAO = "Pode entrar", "Não entra"
PROTOTIPO = "wayfinder:prototype"
SEM_CARTAO = "a entrega não traz o cartão Para decidir com Muda, Blast Radius e Desfazer"
SEM_TITULO = (
    "a primeira frase não diz o que passa a fazer em até 12 palavras, sem nome de arquivo, número ou termo técnico"
)
PROIBIDO = re.compile(r"\b(gast|dinheiro|pag(ar|o|amento)|public|senha|segredo|token|credencia|permiss)", re.I)
AREAS_DA_TELA = ("produto", "regra de mescla", "ação sem volta", "skill novo")
REVISADO = "<!-- factory:reviewed "
DA_REVISAO = re.compile(r"^## Para o dono decidir\n\n\*\*([^*\n]+):\*\* ([^\n]+)\n\nRecomendo: ([^\n]+)$", re.M)
PROVA_ADIADA = re.compile(r"^- Próxima ação: (Autoriza entrar na main .+)$", re.M)
FORA_DA_TELA = "gasto, publicação, senha ou permissão não passa pela tela"
SIM_REGISTRADO = "o sim deste commit já está registrado e a etiqueta continua"
POR_PAGINA = 100
SEM_PROTOTIPO = "Não deu para ler o protótipo no ramo etapa/{}."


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


def o_que_muda(corpo):
    cartao = pergunta_do_dono.cartao_para_decidir(corpo)
    if not all(cartao[nome] for nome in ("Muda", "Blast Radius", "Desfazer")):
        return SEM_CARTAO
    if not (titulo := pergunta_do_dono.titulo_claro(cartao["Muda"])):
        return SEM_TITULO
    saber = [f"Muda: {cartao['Muda']}", f"Risco: {cartao['Blast Radius']}"]
    return dict(titulo=titulo, saber=saber, se_errar=f"Desfazer: {cartao['Desfazer']}", conselho=cartao["Recomendo"])


def do_fluxo(cliente, pendencia, comentarios):
    corpo = next(um["body"] for um in reversed(comentarios) if pendencia.sha in (um["body"] or ""))
    dito = o_que_muda(corpo)
    if isinstance(dito, str):
        return dito
    numero, verbo = pendencia.numero, "atualiza" if "pull_request" in pendencia.item else "abre"
    ficha = sim_ou_nao(
        f"Aprovar só {verbo} a PR. Entrar de vez pede outro sim.",
        titulo=dito["titulo"],
        saber="\n".join(dito["saber"]),
        se_errar=dito["se_errar"],
        recomendada=SIM,
        motivo="o trabalho está guardado e espera",
    )
    return dict(caso="fluxo", sha=pendencia.sha, chave=f"fluxo:{numero}:{pendencia.sha}", ficha=ficha)


def decisao_da_revisao(comentarios, so_a_ultima):
    revisoes = [um["body"].replace("\r\n", "\n") for um in comentarios if REVISADO in (um["body"] or "")]
    achadas = [DA_REVISAO.findall(corpo) for corpo in (revisoes[-1:] if so_a_ultima else revisoes)]
    return next((lidas[-1] for lidas in reversed(achadas) if lidas), None)


def pedido_da_revisao(dados, comentarios):
    registros, head, motivo = dados["registros"], dados["head"], dados.get("sim_do_pedido")
    if PROIBIDO.search(motivo or ""):
        return FORA_DA_TELA
    if not laco.pergunta(dados) and not rigor.pede_pessoa(registros, head, dados["arquivos"]):
        return None
    pediu_agora = rigor.ditos_de_pessoa(do_head_de(com_veredito(registros), head))
    if not (decisao := decisao_da_revisao(comentarios, so_a_ultima=bool(pediu_agora))):
        so_o_cartao = motivo and not pediu_agora
        return None if so_o_cartao else "a revisão pede o dono e não deixou a pergunta escrita"
    area, pergunta, _ = decisao
    return decisao if area in AREAS_DA_TELA and not PROIBIDO.search(pergunta) else FORA_DA_TELA


def ficha_da_mescla(dados, pedido, aviso):
    dito = o_que_muda(dados["corpo"])
    if isinstance(dito, str):
        return dito
    _, pergunta, conselho = pedido or ("", "", dito["conselho"])
    linhas = dito["saber"]
    if adiada := PROVA_ADIADA.search(aviso):
        linhas.append(adiada[1])
    if pedido:
        linhas += [f"A revisão pergunta: {pergunta}", f"A revisão recomenda: {conselho}"]
    return sim_ou_nao(
        "Aprovar deixa a mudança entrar.",
        titulo=dito["titulo"],
        saber="\n".join(linhas),
        se_errar=dito["se_errar"],
        recomendada=NAO if conselho.casefold().startswith(("não", "nao")) else SIM,
        motivo=" ".join((conselho or "a revisão aprovou este commit").split()[:8]),
    )


def da_mescla(cliente, numero, comentarios, aviso):
    dados = sim_no_pedido.ler_julgada(cliente, numero)
    pedido = pedido_da_revisao(dados, comentarios)
    if isinstance(pedido, str):
        return pedido
    sim = crew.module("crew_sim")
    try:
        sim.parecer_que_aprova(dados)
    except sim.Recusa:
        return "o commit atual não tem parecer que aprove"
    if sim.sim_no_head(dados):
        return SIM_REGISTRADO
    ficha, head = ficha_da_mescla(dados, pedido, aviso), dados["head"]
    if isinstance(ficha, str):
        return ficha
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
        return FORA_DA_TELA
    if not (titulo := pergunta_do_dono.titulo_claro(bloco["pergunta"])):
        return SEM_TITULO
    opcoes = [dict(nome=nome) for nome in bloco["opcoes"]]
    return dict({campo: bloco[campo] for campo in pergunta_do_dono.CAMPOS}, titulo=titulo, opcoes=opcoes)


def de_produto(cliente, numero, comentarios):
    ident, bloco = do_bloco(comentarios, atualiza_falha.PERGUNTA)
    ficha = ficha_do_bloco(bloco)
    if isinstance(ficha, str):
        return ficha
    head = cliente.pedir("GET", f"pulls/{numero}")["head"]["sha"]
    return dict(caso="produto", sha=head, chave=f"produto:{numero}:{ident}:{head}", ficha=ficha)


def ler_prototipo(cliente, sha):
    arquivo = cliente.pedir("GET", f"contents/prototipo.html?ref={sha}")
    if arquivo["encoding"] != "base64":
        arquivo = cliente.pedir("GET", f"git/blobs/{arquivo['sha']}")
    return base64.b64decode(arquivo["content"])


def versao_do_prototipo(cliente, numero):
    sha = ""
    try:
        sha = cliente.pedir("GET", f"git/ref/heads/etapa/{numero}")["object"]["sha"]
        ler_prototipo(cliente, sha)
    except github_api.ErroDoGitHub as erro:
        if "respondeu 404 " not in str(erro):
            raise
        return sha, False
    return sha, True


def do_prototipo(cliente, numero, comentarios):
    ident, bloco = do_bloco(comentarios)
    ficha = ficha_do_bloco(bloco)
    if isinstance(ficha, str):
        return ficha
    sha, legivel = versao_do_prototipo(cliente, numero)
    extra = dict(link=f"/prototipo/{numero}") if legivel else dict(link="", saber=SEM_PROTOTIPO.format(numero))
    chave = f"prototipo:{numero}:{ident}:{sha}"
    return dict(caso="prototipo", sha=sha, chave=chave, ficha=dict(ficha, **extra))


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
            return da_mescla(cliente, numero, comentarios, achada.string)
    if PROTOTIPO in etiquetas(item):
        return do_prototipo(cliente, numero, comentarios)
    return "parada sem pergunta que a tela entenda"
