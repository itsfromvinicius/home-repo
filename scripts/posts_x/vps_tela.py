import contextlib
import re
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

from scripts.posts_x import conta, site, texto, vps_video
from scripts.posts_x.destino import SESSAO_CAIU

PRAZO_DO_BOTAO_MS = 10_000
PRAZO_DO_CLIQUE_MS = 5_000
JANELA = "[role=dialog][data-composer]"
PARTE = f"{JANELA} [data-media-upload-dropzone]"
ARQUIVO = f"{JANELA} input[type=file]"
ANEXO = "li[data-media-tile]"
ESTRANHOS = 'iframe[src*="captcha" i], iframe[title*="captcha" i], iframe[src*="arkose"], iframe[src*="challenge"], iframe[title*="challenge" i], [role=alertdialog]'
OUTRA_JANELA = "[role=dialog]:not([data-composer]):visible, dialog[open]:visible"
ALERTA = "[role=alert]:visible"
CONTA = 'button[aria-label="Account menu"]:visible'
LIMITE_DO_X = re.compile(
    r"(might|may) be automated|(reached|over|exceeded) (your|the) [\w ]{0,30}limit|you can['’]t (post|perform)|unable to post"
    r"|(atingiu|passou d?o) [\w ]{0,30}limite|parece (ser )?automatizad|não é possível postar",
    re.I,
)
LIMITOU = "o X avisou que limitou os posts"
FORA_DO_AVISO = "article, textarea, [contenteditable], aside"
TEXTO_DO_X = """fora => {
  const lidas = [], letras = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
  while (letras.nextNode()) {
    const pai = letras.currentNode.parentElement
    if (!pai.closest(fora) && pai.checkVisibility()) lidas.push(letras.currentNode.data)
  }
  return lidas.join(' ')
}"""
POSTS = """artigos => artigos.map(artigo => {
  const corpo = artigo.querySelector('[id$="-text"]') ?? artigo.querySelector('div[dir="auto"][lang]')
  const hora = artigo.querySelector('a[id$="-time"]') ?? [...artigo.querySelectorAll('a[href*="/status/"]')].find(a => /\\/status\\/\\d+$/.test(a.getAttribute('href')))
  const letras = no => no.nodeType === 3 ? no.data : no.nodeName === 'IMG' ? no.alt : [...no.childNodes].map(letras).join('')
  return [hora?.getAttribute('href') ?? '', corpo ? letras(corpo) : '']
})"""
LEGENDA = """(artigo, endereco) => {
  const linha = document.createElement('div')
  linha.textContent = endereco
  linha.style.cssText = 'padding:12px 0;font:15px sans-serif;word-break:break-all'
  artigo.append(linha)
}"""
EPOCA_DO_X = 1_288_834_974_657
FOLGA_DO_RELOGIO = 120
ASSENTAR_MS = 3000
ESPERA_NA_TELA = 15
ESPERA_NO_PERFIL = 10
ESPERA_DA_THREAD = 30


class Bloqueio(RuntimeError):
    pass


def _lido(pagina):
    return " ".join(pagina.evaluate(TEXTO_DO_X, FORA_DO_AVISO).split())


def sem_aviso(pagina):
    caminho = urlsplit(pagina.url).path
    if "/account/access" in caminho:
        raise Bloqueio(site.PEDIU)
    if re.search(r"/(login|logout|flow|onboarding)\b", caminho) or pagina.locator(site.LOGIN).count():
        raise Bloqueio(SESSAO_CAIU)
    lido = _lido(pagina)
    if site.VERIFICACAO.search(lido):
        raise Bloqueio(site.PEDIU)
    if LIMITE_DO_X.search(lido):
        raise Bloqueio(LIMITOU)
    if pagina.locator(ESTRANHOS).count() or pagina.locator(OUTRA_JANELA).count():
        raise Bloqueio("o X abriu um aviso ou um captcha")
    if any(aviso.strip() for aviso in pagina.locator(ALERTA).all_inner_texts()):
        raise Bloqueio("o X mostrou um alerta que o robô não conhece")


def abrir(pagina, base):
    pagina.goto(f"{base}/compose/post")
    try:
        pagina.locator(f"{PARTE} textarea").first.wait_for()
    finally:
        sem_aviso(pagina)
    aberta = pagina.locator(CONTA).first.inner_text()
    if not re.search(rf"@{conta.ARROBA}(?!\w)", aberta, re.I):
        raise Bloqueio(f"a conta aberta na VPS não é @{conta.ARROBA}")
    if (
        any(campo.input_value() for campo in pagina.locator(f"{JANELA} textarea").all())
        or pagina.locator(f"{JANELA} {ANEXO}").count()
    ):
        raise site.TelaDiferente("a janela do X abriu com um rascunho dentro")


def _botao(pagina, partes):
    return pagina.locator(JANELA).get_by_role("button", name="Post" if len(partes) == 1 else "Post all", exact=True)


def _anexar(pagina, indice, anexos, temporaria):
    arquivos = []
    for ordem, anexo in enumerate(anexos):
        arquivos.append(temporaria / f"{indice}-{ordem}-{site._nome_do_anexo(anexo)}")
        arquivos[-1].write_bytes(anexo)
    pagina.locator(ARQUIVO).last.set_input_files(arquivos)
    pagina.locator(PARTE).nth(indice).locator(ANEXO).nth(len(anexos) - 1).wait_for()


def montar(pagina, partes):
    with tempfile.TemporaryDirectory() as temporaria:
        for indice, parte in enumerate(partes):
            if indice:
                pagina.locator(JANELA).get_by_role("button", name="Add another post").click()
            campo = pagina.locator(PARTE).nth(indice).locator("textarea")
            campo.click()
            pagina.keyboard.insert_text(parte.texto)
            if parte.anexos:
                _anexar(pagina, indice, parte.anexos, Path(temporaria))
        _esperar_o_botao(pagina, partes)


def _esperar_o_botao(pagina, partes):
    botao = _botao(pagina, partes)
    if vps_video.tem(partes):
        vps_video.esperar_o_preparo(pagina, pagina.locator(JANELA), botao)
    for _ in range(site.ESPERA_MS // 500):
        if botao.is_enabled():
            break
        pagina.wait_for_timeout(500)
    if any(p.anexos for p in partes):
        pagina.wait_for_timeout(ASSENTAR_MS)


def conferir(pagina, partes):
    sem_aviso(pagina)
    blocos = pagina.locator(PARTE)
    if blocos.count() != len(partes) or pagina.locator(f"{JANELA} textarea").count() != len(partes):
        raise site.TelaDiferente("a janela não tem o número certo de campos de texto")
    for indice, parte in enumerate(partes):
        bloco = blocos.nth(indice)
        if bloco.locator("textarea").input_value() != parte.texto:
            raise site.TelaDiferente("o texto na tela não é o aprovado")
        if bloco.locator(ANEXO).count() != len(parte.anexos):
            raise site.TelaDiferente("o anexo na tela não é o aprovado")
        segundos = vps_video.da_parte(parte)
        if segundos is not None and not vps_video.o_mesmo(bloco.locator(ANEXO), segundos):
            raise site.TelaDiferente("o vídeo na tela não é o aprovado")
    if pagina.locator(f"{JANELA} button[aria-label^=Retry]:visible").count():
        raise site.TelaDiferente("o anexo não subiu")
    vps_video.barrar_se_preparando(pagina.locator(JANELA), partes)
    try:
        _botao(pagina, partes).click(trial=True, timeout=PRAZO_DO_BOTAO_MS)
    except Exception:
        raise site.TelaDiferente("o botão de enviar está coberto ou não está pronto") from None


def clicar(pagina, partes):
    _botao(pagina, partes).click(timeout=PRAZO_DO_CLIQUE_MS)


def _numero(endereco):
    achado = re.fullmatch(rf"/{conta.ARROBA}/status/(\d+)", urlsplit(endereco).path, re.I)
    return achado[1] if achado else None


def quando_saiu(numero):
    return ((int(numero) >> 22) + EPOCA_DO_X) / 1000


def _na_tela(pagina, partes, achados, desde):
    for endereco, escrito in pagina.locator("article").evaluate_all(POSTS):
        numero = _numero(endereco)
        if not numero or quando_saiu(numero) < desde or numero in achados.values():
            continue
        cabem = [i for i, p in enumerate(partes) if i not in achados and texto.igual(p.texto) == texto.igual(escrito)]
        if cabem:
            achados[cabem[0]] = numero


def _procurar(pagina, partes, achados, espera):
    segundos, desde, limites = espera
    for _ in range(segundos * 2):
        _na_tela(pagina, partes, achados, desde)
        if len(achados) == len(partes):
            return
        with contextlib.suppress(Exception):
            limites += LIMITE_DO_X.findall(_lido(pagina))
        pagina.wait_for_timeout(500)
    sem_aviso(pagina)


@contextlib.contextmanager
def _barrar_se_limitou(partes, achados):
    limites, erro = [], None
    try:
        yield limites
    except Exception as visto:
        erro = visto
    mais_especifico = isinstance(erro, Bloqueio) and str(erro) != SESSAO_CAIU
    if limites and len(achados) < len(partes) and not mais_especifico:
        raise Bloqueio(LIMITOU) from erro
    if erro:
        raise erro


def confirmar(pagina, base, partes, achados):
    desde = time.time() - FOLGA_DO_RELOGIO
    with _barrar_se_limitou(partes, achados) as limites:
        _procurar(pagina, partes, achados, (ESPERA_NA_TELA, desde, limites))
        for _ in range(3):
            if 0 in achados:
                break
            pagina.goto(f"{base}/{conta.ARROBA}")
            _procurar(pagina, partes, achados, (ESPERA_NO_PERFIL, desde, limites))
        if 0 in achados and len(achados) < len(partes):
            pagina.goto(f"{base}/{conta.ARROBA}/status/{achados[0]}")
            _procurar(pagina, partes, achados, (ESPERA_DA_THREAD, desde, limites))


def _do_post(base, numero):
    endereco = f"/{conta.ARROBA}/status/{numero}"
    return f"{base}{endereco}", f'article:has(a[href="{endereco}"])'


def video_no_ar(pagina, base, numero, segundos):
    return vps_video.no_ar(pagina, *_do_post(base, numero), segundos)


def fotografar(pagina, base, numero, destino):
    endereco, artigo = _do_post(base, numero)
    pagina.goto(endereco)
    artigo = pagina.locator(artigo).first
    artigo.wait_for()
    pagina.wait_for_timeout(ASSENTAR_MS)
    artigo.evaluate(LEGENDA, pagina.url)
    artigo.screenshot(path=destino)
