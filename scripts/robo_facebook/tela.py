import re
from urllib.parse import parse_qs, urljoin, urlsplit

from scripts.robo_facebook.pedido import AMIGOS, SO_EU, TODOS, normal

ESPERA_MS = 20_000
ESPERA_DO_ANEXO_S = 300
ESPERA_DO_POST_S = 60
ASSENTAR_MS = 3000
PRAZO_DO_CLIQUE_MS = 5000
NOMES = {SO_EU: ("Only me", "Somente eu"), AMIGOS: ("Friends", "Amigos"), TODOS: ("Public", "Público")}
ABRIR = re.compile(r"What['’]s on your mind|No que você está pensando", re.I)
TITULO = re.compile(r"^(Create post|Criar post|Criar publicação)$", re.I)
PUBLICAR = re.compile(r"^(Post|Publicar|Postar)$")
PRONTO = re.compile(r"^(Done|Concluir|Concluído)$")
FOTO = re.compile(r"^(Photo.video|Foto.vídeo)$", re.I)
CAMPO = "[role=textbox][contenteditable=true]"
PRIVACIDADE = '[role=button][aria-label*="privacy" i], [role=button][aria-label*="privacidade" i]'
SELO_DE_PUBLICO = '[aria-label^="Shared with" i], [aria-label^="Compartilhado com" i]'
ANEXO = 'img[src^="blob:"], video'
ARTIGO = "[role=article]"
ENDERECO_DE_POST = re.compile(r"/posts/|/permalink\.php|/story\.php|/photo|/reel/|/videos/|/watch")
ESTRANHOS = 'iframe[src*="captcha" i], iframe[title*="captcha" i], iframe[src*="arkose" i], iframe[src*="challenge" i], input[type=password]:visible'
CAMINHO_ESTRANHO = re.compile(
    r"/(login|checkpoint|two_step_verification|two_factor|recover|confirmemail|cookie)\b", re.I
)
AVISOS = re.compile(
    r"confirm (your identity|it['’]s you|you['’]re human)|temporar(ily|iamente) (blocked|restricted|bloquead|restring)"
    r"|account (is|has been|was) (restricted|suspended|disabled|locked)|we limit how often|security check|automated behaviou?r|session expired"
    r"|confirme (sua identidade|que é você|que você é humano)|conta (foi |está )?(restrita|suspensa|desativada|bloqueada)"
    r"|limitamos a frequência|verificação de segurança|comportamento automatizado|sessão expirou",
    re.I,
)
TEXTO_FORA_DO_POST = """() => {
  const lidas = [], letras = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
  while (letras.nextNode()) {
    const pai = letras.currentNode.parentElement
    if (!pai.closest('[role=article], [contenteditable], script, style') && pai.checkVisibility()) lidas.push(letras.currentNode.data)
  }
  return lidas.join(' ')
}"""


class Bloqueio(RuntimeError):
    pass


class TelaDiferente(RuntimeError):
    pass


def perfil(endereco):
    partes = urlsplit(endereco)
    if partes.path.rstrip("/") == "/profile.php":
        return parse_qs(partes.query).get("id", [""])[0]
    return partes.path.strip("/").lower()


def _dialogo(pagina):
    return pagina.locator("[role=dialog]").filter(has=pagina.get_by_role("heading", name=TITULO))


def sem_aviso(pagina, *, confirmacao=None):
    if CAMINHO_ESTRANHO.search(urlsplit(pagina.url).path):
        raise Bloqueio("o Facebook pediu login ou confirmação")
    if pagina.locator(ESTRANHOS).count():
        raise Bloqueio("o Facebook abriu um captcha ou pediu a senha")
    if AVISOS.search(" ".join(pagina.evaluate(TEXTO_FORA_DO_POST).split())):
        raise Bloqueio("o Facebook mostrou um aviso sobre a conta")
    conhecidas = _dialogo(pagina).count() + pagina.locator(f"[role=dialog]:has({ARTIGO})").count()
    if confirmacao is not None:
        conhecidas = int(confirmacao.count() == 1)
    if pagina.locator("[role=dialog]:visible, [role=alertdialog]:visible").count() > conhecidas:
        raise Bloqueio("o Facebook abriu uma janela que o robô não conhece")


def _no_perfil(pagina, base, conta):
    pagina.goto(f"{base}/me")
    pagina.get_by_role("heading", name=conta["nome"], exact=True).first.wait_for()
    sem_aviso(pagina)
    if perfil(pagina.url) != str(conta["perfil"]).lower():
        raise Bloqueio("a conta aberta não é o perfil combinado")


def _esperar_a_tela(pagina, passo):
    try:
        passo()
    finally:
        sem_aviso(pagina)


def abrir(pagina, base, pedido, conta):
    _esperar_a_tela(pagina, lambda: _no_perfil(pagina, base, conta))
    if _artigos_com(pagina, pedido.texto):
        raise TelaDiferente("já há no perfil um post com este texto")
    pagina.get_by_role("button", name=ABRIR).first.click()
    dialogo = _dialogo(pagina)
    _esperar_a_tela(pagina, dialogo.locator(CAMPO).wait_for)
    if not dialogo.get_by_text(conta["nome"], exact=True).count():
        raise Bloqueio("a janela de postar está em nome de outra conta")
    if normal(dialogo.locator(CAMPO).inner_text()) or dialogo.locator(ANEXO).count():
        raise TelaDiferente("a janela de postar abriu com um rascunho dentro")


def _publico_do_rotulo(rotulo):
    for publico, nomes in NOMES.items():
        if re.search(rf"\b(with|com)( your| seus)? ({'|'.join(map(re.escape, nomes))})\.?$", rotulo.strip(), re.I):
            return publico
    return ""


def _publico_na_tela(dialogo):
    botoes = dialogo.locator(PRIVACIDADE)
    if botoes.count() != 1:
        raise TelaDiferente("não achei o botão do público")
    return _publico_do_rotulo(botoes.get_attribute("aria-label"))


def _escolher_publico(pagina, publico):
    dialogo = _dialogo(pagina)
    if _publico_na_tela(dialogo) == publico:
        return
    dialogo.locator(PRIVACIDADE).click()
    nomes = "|".join(map(re.escape, NOMES[publico]))
    pagina.get_by_role("radio", name=re.compile(rf"^({nomes})(?!\w| except| exceto)", re.I)).click()
    pagina.get_by_role("button", name=PRONTO).click()
    dialogo.locator(CAMPO).wait_for()


def _escrever(pagina, texto):
    _dialogo(pagina).locator(CAMPO).click()
    for indice, linha in enumerate(texto.split("\n")):
        if indice:
            pagina.keyboard.press("Shift+Enter")
        if linha:
            pagina.keyboard.insert_text(linha)


def _botao(pagina):
    return _dialogo(pagina).get_by_role("button", name=PUBLICAR)


def _anexar(pagina, anexos):
    dialogo = _dialogo(pagina)
    if not dialogo.locator("input[type=file]").count():
        dialogo.get_by_role("button", name=FOTO).click()
    entrada = dialogo.locator("input[type=file]").first
    entrada.wait_for(state="attached")
    entrada.set_input_files([str(a) for a in anexos])
    for _ in range(ESPERA_DO_ANEXO_S):
        subindo = dialogo.locator("[role=progressbar]:visible").count()
        if dialogo.locator(ANEXO).count() >= len(anexos) and not subindo and _botao(pagina).is_enabled():
            return pagina.wait_for_timeout(ASSENTAR_MS)
        pagina.wait_for_timeout(1000)
    raise TelaDiferente("o anexo não terminou de subir")


def montar(pagina, pedido):
    _escolher_publico(pagina, pedido.publico)
    _escrever(pagina, pedido.texto)
    if pedido.anexos:
        _anexar(pagina, pedido.anexos)


def conferir(pagina, pedido, conta):
    sem_aviso(pagina)
    dialogo = _dialogo(pagina)
    if not dialogo.get_by_text(conta["nome"], exact=True).count():
        raise Bloqueio("a janela de postar está em nome de outra conta")
    if _publico_na_tela(dialogo) != pedido.publico:
        raise TelaDiferente(f"o público na tela não é «{pedido.publico}»")
    if normal(dialogo.locator(CAMPO).inner_text()) != pedido.texto:
        raise TelaDiferente("o texto na tela não é o aprovado")
    videos = dialogo.locator("video").count()
    if dialogo.locator(ANEXO).count() != len(pedido.anexos) or videos != len(pedido.videos):
        raise TelaDiferente("os anexos na tela não são os aprovados")
    try:
        _botao(pagina).click(trial=True, timeout=PRAZO_DO_CLIQUE_MS)
    except Exception:
        raise TelaDiferente("o botão de publicar está coberto ou não está pronto") from None


def clicar(pagina):
    _botao(pagina).click(timeout=PRAZO_DO_CLIQUE_MS)


def _artigos_com(pagina, texto):
    return pagina.locator(ARTIGO).filter(has_text=re.compile(r"\s*".join(map(re.escape, texto.split()[:12])))).all()


def _endereco(artigo, base):
    for link in artigo.locator("a[href]").all():
        inteiro = urljoin(base, link.get_attribute("href"))
        if ENDERECO_DE_POST.search(inteiro) and urlsplit(inteiro).netloc == urlsplit(base).netloc:
            return inteiro
    return ""


def _esperar_a_janela_fechar(pagina):
    for _ in range(ESPERA_DO_POST_S):
        if not _dialogo(pagina).count():
            return
        pagina.wait_for_timeout(1000)
    sem_aviso(pagina)
    raise TelaDiferente("a janela de postar não fechou")


def confirmar(pagina, base, pedido, conta):
    _esperar_a_janela_fechar(pagina)
    sem_aviso(pagina)
    for _ in range(3):
        pagina.wait_for_timeout(ASSENTAR_MS)
        _no_perfil(pagina, base, conta)
        achados = {e for e in (_endereco(a, base) for a in _artigos_com(pagina, pedido.texto)) if e}
        if len(achados) == 1:
            return achados.pop()
    raise TelaDiferente("não achei no perfil um post só, com este texto e com link")


def abrir_o_post(pagina, link, destino):
    pagina.goto(link)
    pagina.locator(ARTIGO).first.wait_for()
    pagina.wait_for_timeout(ASSENTAR_MS)
    sem_aviso(pagina)
    pagina.screenshot(path=destino)


def provar(pagina, pedido, conta):
    artigo = pagina.locator(ARTIGO).first
    if not artigo.get_by_text(conta["nome"], exact=True).count():
        raise TelaDiferente("o post aberto pelo link não é desta conta")
    if pedido.texto not in normal(artigo.inner_text()):
        raise TelaDiferente("o texto do post no ar não é o aprovado")
    rotulos = [s.get_attribute("aria-label") for s in artigo.locator(SELO_DE_PUBLICO).all()]
    if [_publico_do_rotulo(r) for r in rotulos] != [pedido.publico]:
        raise TelaDiferente(f"o post no ar não mostra o público «{pedido.publico}»")
