import json
import re
from typing import NamedTuple
from urllib.parse import urljoin, urlsplit

from scripts.coletor import guarda
from scripts.robo_facebook import pedido, postar, tela

ACOES = re.compile(r"^(Actions for this post|Ações (desta|para esta) publicação)$", re.I)
EXCLUIR = re.compile(r"^(Delete post|Excluir publicação)$", re.I)
PERGUNTA = re.compile(r"^(Delete post|Excluir publicação)\?$", re.I)
CONFIRMAR = re.compile(r"^(Delete|Excluir)$", re.I)
INDISPONIVEL = re.compile(
    r"^(This content isn['’]t available right now|Este conteúdo não está disponível no momento)\.?$", re.I
)


class Alvo(NamedTuple):
    post: pedido.Pedido
    conta: dict
    link: str


def _exigir(certo, motivo):
    if not certo:
        raise pedido.Recusado(motivo)


def _recibo(robo, post, selo):
    arquivo = robo.casa / "tentativas" / f"{post.nome}.json"
    recibo = json.loads(arquivo.read_text(encoding="utf-8"))
    _exigir(recibo["estado"] == "SAIU" and recibo["nome"] == post.nome, "sem envio confirmado")
    _exigir(selo == recibo["selo"] == pedido.selo(post), "pedido ou selo diferente do envio")
    _exigir(recibo["texto"] == postar._marca_do_texto(post.texto), "texto diferente do recibo")
    conta = postar._conta(robo.casa)
    _exigir(recibo.get("perfil") == conta["perfil"], "perfil diferente ou ausente no recibo")
    link = recibo["link"]
    _validar_link(robo, conta, link)
    _exigir(recibo.get("envio") == postar.marca_do_envio(recibo), "recibo alterado")
    return Alvo(post, conta, link)


def _validar_link(robo, conta, link):
    prefixo = f"{robo.base}/{conta['perfil']}/posts/"
    _exigir(re.fullmatch(re.escape(prefixo) + r"[a-zA-Z0-9]+/?", link), "link não reconhecido")


def _artigo(pagina, conta, link):
    _exigir(pagina.url == link, "o link foi redirecionado")
    artigo = pagina.locator(tela.ARTIGO)
    _exigir(artigo.count() == 1 and artigo.is_visible(), "não há um único post")
    _exigir(tela._endereco(artigo, link) == link, "link do post diferente do recibo")
    autor = artigo.get_by_role("link", name=conta["nome"], exact=True)
    _exigir(autor.is_visible(), "autor ausente")
    endereco = urljoin(link, autor.get_attribute("href"))
    _exigir(
        endereco.startswith(f"{urlsplit(link).scheme}://{urlsplit(link).netloc}/")
        and tela.perfil(endereco) == str(conta["perfil"]).lower(),
        "outro autor",
    )
    return artigo


def _post(pagina, post, conta, link):
    artigo = _artigo(pagina, conta, link)
    mensagem = artigo.locator('[data-ad-preview="message"]')
    _exigir(mensagem.is_visible() and pedido.normal(mensagem.inner_text()) == post.texto, "outro texto")
    tela.provar(pagina, post, conta)
    return artigo


def _perfil(pagina, robo, alvo, antes):
    post, conta, link = alvo
    tela._no_perfil(pagina, robo.base, conta)
    _exigir(pagina.url.startswith(robo.base + "/"), "perfil redirecionado")
    pagina.wait_for_timeout(tela.ASSENTAR_MS)
    tela.sem_aviso(pagina)
    _exigir(pagina.get_by_role("button", name=tela.ABRIR).count() == 1, "perfil não carregou")
    artigos = pagina.locator(tela.ARTIGO).all()
    vazio = pagina.get_by_text(re.compile(r"^(No posts yet|Nenhuma publicação ainda)$")).is_visible()
    _exigir(artigos or vazio, "lista do perfil não carregou")
    achados = [a for a in artigos if _tem_link(a, link)]
    textos = tela._artigos_com(pagina, post.texto)
    if antes:
        _exigir(
            len(achados) == len(textos) == 1 and tela._endereco(next(iter(textos)), robo.base) == link,
            "post não identificado no perfil",
        )
    else:
        _exigir(not achados and not textos, "post ainda no perfil")


def _tem_link(artigo, link):
    return any(urljoin(link, a.get_attribute("href")) == link for a in artigo.locator("a[href]").all())


def _excluir(pagina, robo, alvo, marca):
    _exigir(not pagina.get_by_role("menu").count(), "menu já aberto")
    artigo = _post(pagina, *alvo)
    artigo.get_by_role("button", name=ACOES).click()
    tela.sem_aviso(pagina)
    _exigir(not postar._parado(robo.casa), "robô parado")
    _post(pagina, *alvo).get_by_role("menuitem", name=EXCLUIR).click()
    dialogo = pagina.locator('[role="dialog"]:visible').filter(has=pagina.get_by_role("heading", name=PERGUNTA))
    dialogo.wait_for()
    tela.sem_aviso(pagina, confirmacao=dialogo)
    confirmar = dialogo.get_by_role("button", name=CONFIRMAR)
    confirmar.wait_for()
    _exigir(confirmar.is_enabled(), "confirmação desativada")
    _post(pagina, *alvo)
    _exigir(not postar._parado(robo.casa), "robô parado")
    marca.touch(exist_ok=False)
    confirmar.click(timeout=tela.PRAZO_DO_CLIQUE_MS)
    dialogo.wait_for(state="detached")


def _provar(pagina, robo, alvo, pasta):
    pagina.goto(alvo.link)
    pagina.get_by_text(INDISPONIVEL).wait_for()
    tela.sem_aviso(pagina)
    _exigir(
        pagina.url == alvo.link and not pagina.locator(tela.ARTIGO).count(), "link ainda disponível ou redirecionado"
    )
    pagina.screenshot(path=pasta / "2-indisponivel.png")
    _perfil(pagina, robo, alvo, antes=False)
    pagina.screenshot(path=pasta / "3-perfil.png")


def _remover(robo, post, selo, marca):
    alvo = _recibo(robo, post, selo)
    pasta = marca.parent
    _exigir(not postar._parado(robo.casa), "robô parado")
    with robo.navegador(tela.ESPERA_MS) as pagina:
        try:
            _perfil(pagina, robo, alvo, antes=True)
            tela.abrir_o_post(pagina, alvo.link, pasta / "1-antes.png")
            _excluir(pagina, robo, alvo, marca)
            _provar(pagina, robo, alvo, pasta)
        except Exception as erro:
            postar._bloqueou(robo, pagina, erro)
            raise


def _motivo(erro):
    if isinstance(erro, (pedido.Recusado, tela.TelaDiferente, tela.Bloqueio)):
        return str(erro)
    return type(erro).__name__


def remover(robo, nome, selo):
    pedido.conferir_nome(nome)
    with guarda.tranca(robo.casa):
        pasta = robo.casa / "exclusoes" / nome
        marca = pasta / "confirmar"
        try:
            guarda.pasta_privada(pasta)
            if marca.exists():
                return "RECUSADO: já houve tentativa de exclusão; não repetir"
            _remover(robo, pedido.ler(robo.casa, nome), selo, marca)
            guarda.trocar(
                pasta / "resultado.txt",
                "Link indisponível e ausente do perfil na mesma sessão. Sem login não provado.\n",
            )
        except Exception as erro:
            motivo = _motivo(erro)
            dito = f"NÃO SEI: {motivo}. Não repetir" if marca.exists() else f"NADA FEITO: {motivo}"
            robo.avisar(f"Robô do Facebook, exclusão de {nome}: {dito}")
            return dito
        return f"APAGADO na mesma sessão. Sem login não provado. Provas: {pasta}"


def _opcoes(pagina, artigo):
    _exigir(not pagina.get_by_role("menu").count(), "menu já aberto")
    menu = artigo.get_by_role("menu")
    artigo.get_by_role("button", name=ACOES).click()
    try:
        menu.wait_for()
        tela.sem_aviso(pagina)
        itens = menu.get_by_role("menuitem")
        itens.first.wait_for()
        opcoes = itens.all_inner_texts()
        reconhecida = menu.get_by_role("menuitem", name=EXCLUIR).count() == 1
    finally:
        pagina.keyboard.press("Escape")
        menu.wait_for(state="hidden")
    titulo = "MENU: exclusão reconhecida" if reconhecida else "NADA FEITO: não publicar, exclusão desconhecida"
    return "\n".join([titulo, *opcoes])


def _ler_menu(pagina, robo, conta):
    tela._no_perfil(pagina, robo.base, conta)
    _exigir(pagina.url.startswith(robo.base + "/"), "perfil redirecionado")
    artigo = pagina.locator(tela.ARTIGO).first
    artigo.wait_for()
    link = tela._endereco(artigo, robo.base)
    _validar_link(robo, conta, link)
    pagina.goto(link)
    pagina.locator(tela.ARTIGO).first.wait_for()
    tela.sem_aviso(pagina)
    return _opcoes(pagina, _artigo(pagina, conta, link))


def _consultar(robo):
    _exigir(not postar._parado(robo.casa), "robô parado")
    conta = postar._conta(robo.casa)
    with robo.navegador(tela.ESPERA_MS) as pagina:
        try:
            return _ler_menu(pagina, robo, conta)
        except Exception as erro:
            postar._bloqueou(robo, pagina, erro)
            raise


def menu(robo):
    try:
        with guarda.tranca(robo.casa):
            return _consultar(robo)
    except Exception as erro:
        dito = f"NADA FEITO: {_motivo(erro)}. Não publicar"
        robo.avisar(dito)
        return dito
