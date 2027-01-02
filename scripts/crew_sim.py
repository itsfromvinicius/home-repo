import os
import sys

Fail = None
crew = None

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PASSO = "sim"
AJUDA = (
    'the owner said yes: records "Sim do dono" on the official review of the PR\'s current commit; '
    "the Factory then removes the waiting label and merges when the checks are green. "
    "On a delivery held for changing workflows, it only publishes that commit"
)


class Recusa(Exception):
    pass


def freios():
    if RAIZ not in sys.path:
        sys.path.append(RAIZ)
    from scripts.freios import github_api, registrar_na_pr, registro_da_pr, registro_texto

    return github_api, registrar_na_pr, registro_da_pr, registro_texto


def achados_abertos(registros, head):
    _, registrar, registro, _ = freios()
    do_head = [um for um in registros if registro.veredito_que_reprova(registro.com_veredito([um]), head)]
    abertos = [achado for um in do_head for achado in registro.ler_registro(um)[1] if achado.conserta]
    if not abertos:
        return "veredito " + registro.veredito_que_reprova(registro.com_veredito(do_head), head)
    return "\n".join(registrar.linhas_dos_achados(abertos)[2:])


def parecer_que_aprova(dados):
    registro = freios()[2]
    registros, head = dados["registros"], dados["head"]
    if registro.veredito_que_reprova(registro.com_veredito(registros), head):
        raise Recusa("há achado aberto neste commit; conserte antes do sim:\n" + achados_abertos(registros, head))
    oficiais = [um for um in registros if getattr(um, "revisao_do_dono", None) == head]
    for lidos in (registros, oficiais):
        if falta := registro.falta_da_revisao(lidos, head, dados["autor"]):
            raise Recusa(f"falta um parecer que aprove este commit: {falta}")
    if correcao := registro.correcao_do_registro(registros, head):
        raise Recusa(f"o parecer deste commit foi corrigido: {correcao}")
    return [um for um in oficiais if registro.do_head_de(registro.com_veredito([um]), head)][-1]


def argumentos_do_registro(numero, head, parecer, fala):
    _, registrar, registro, texto = freios()
    linhas = registro.textos_do_registro(parecer)
    campo = {nome: (texto.valores_de(linhas, nome) or [""])[0] for nome in ("Autor", "Revisor", "Risco")}
    produto = [dito for dito in texto.valores_de(linhas, "Muda o produto")[:1] if dito in ("sim", "não", "dúvida")]
    return registrar.ler_argumentos(
        [
            "revisao",
            f"--pr={numero}",
            f"--head={head}",
            f"--autor={campo['Autor']}",
            f"--revisor={campo['Revisor']}",
            f"--risco={campo['Risco']}",
            *[f"--muda-produto={dito}" for dito in produto],
            "--achados=do-parecer",
            "--exige-pessoa=sim",
            f"--sim-do-dono={fala}",
        ]
    )


def registro_com_sim(numero, dados, parecer, fala):
    _, registrar, registro, _ = freios()
    head = dados["head"]
    args = argumentos_do_registro(numero, head, parecer, fala)
    if falta := registrar.falta_dos_argumentos(args, head):
        raise Recusa(falta)
    comentario = registrar.registro_da_revisao(args, head, registro.ler_registro(parecer)[1], "")
    if falta := registro.falta_da_revisao([*dados["registros"], comentario], head, dados["autor"]):
        raise Recusa(f"o check não aceitaria este registro: {falta}")
    return comentario


def sim_no_head(dados):
    registrado = freios()[2].sim_registrado
    return any(registrado(um, dados["head"]) for um in dados["registros"])


def feito(dados, situacao):
    resultado = dict(
        ok=True,
        head=dados["head"],
        sim=situacao,
        next="a Fábrica retira a etiqueta que ela pôs e mescla com os checks verdes; não rode mesclar",
    )
    if "agent:blocked" in dados["etiquetas"]:
        resultado["aviso"] = "a PR segue com agent:blocked, que o sim não retira; veja o motivo no comentário da PR"
    return resultado


def espera_fluxo():
    freios()
    from scripts.fabrica import espera_fluxo

    return espera_fluxo


def so_o_mostrado(atual, mostrado):
    if mostrado and atual != mostrado:
        raise Recusa("a ponta mudou desde a pergunta; o sim não vale para o commit novo")


def publicar_entrega(cliente, numero, fala, mostrado=None):
    modulo = espera_fluxo()
    pendencia = modulo.esperando(cliente, numero)
    if not pendencia:
        return None
    so_o_mostrado(pendencia.sha, mostrado)
    try:
        url = modulo.publicar(cliente, pendencia, fala, os.environ)
    except modulo.Recusa as erro:
        raise Recusa(str(erro)) from erro
    return dict(
        ok=True,
        head=pendencia.sha,
        sim="publicado",
        url=url,
        next="a revisão normal segue; a mescla pede o sim dela, se precisar",
    )


def registrar_sim(cliente, numero, fala, mostrado=None):
    if publicado := publicar_entrega(cliente, numero, fala, mostrado):
        return publicado
    ler_pr = freios()[0].ler_pr
    if cliente.pedir("GET", f"pulls/{numero}")["state"] != "open":
        raise Recusa("a PR não está aberta")
    dados = ler_pr(cliente, numero)
    so_o_mostrado(dados["head"], mostrado)
    parecer = parecer_que_aprova(dados)
    if sim_no_head(dados):
        return feito(dados, "já registrado")
    corpo = {"body": registro_com_sim(numero, dados, parecer, fala), "event": "COMMENT", "commit_id": dados["head"]}
    cliente.pedir("POST", f"pulls/{numero}/reviews", corpo)
    depois = ler_pr(cliente, numero)
    if depois["head"] != dados["head"]:
        raise Recusa("a ponta mudou durante o comando; leve o commit novo ao dono e rode de novo")
    if not sim_no_head(depois):
        raise Recusa("o GitHub não reconheceu o registro como do dono do repositório; confira a conta do gh")
    return feito(depois, "registrado")


def comando(a):
    crew.module("crew_chefes").so_o_superior()
    alvo = crew.module("crew_mesclar").alvo_de(a.pr)
    github_api = freios()[0]
    try:
        cliente = github_api.Cliente(dict(os.environ, GITHUB_REPOSITORY=alvo.slug))
        return dict(registrar_sim(cliente, alvo.numero, a.fala), pr=alvo.chave)
    except (Recusa, github_api.ErroDoGitHub) as erro:
        raise Fail(PASSO, str(erro)) from erro


def registrar(sub):
    s = sub.add_parser(PASSO, help=AJUDA)
    s.add_argument("pr", help="N (home-repo), <repo>#N ou <dono/repo>#N")
    s.add_argument("fala", help="the owner's own words, one line")
    s.set_defaults(fn=comando)
