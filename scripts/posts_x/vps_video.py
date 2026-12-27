import struct

from scripts.posts_x import site
from scripts.posts_x.caminho import eh_video

ACEITA = "aceita.txt"
MAIOR = 50 * 1024 * 1024
MENOS_TEMPO, MAIS_TEMPO = 0.5, 140
FOLGA = 1.0
ESPERA_DO_PREPARO_MS = 300_000
PRONTO_SEGUIDO = 10
ESPERA_NO_AR = 20
VOLTAS_NO_AR = 3
PREPARANDO = '[role=progressbar]:not([aria-label$=" characters"]):visible'
REPETIR = "button[aria-label^=Retry]:visible"
SEGUNDOS = "videos => videos.map(video => Number.isFinite(video.duration) ? video.duration : 0)"


def duracao(dados):
    onde = dados.find(b"mvhd")
    if onde < 0:
        return 0
    formato, salto = (">IQ", 24) if dados[onde + 4 : onde + 5] == b"\x01" else (">II", 16)
    try:
        escala, total = struct.unpack_from(formato, dados, onde + salto)
    except struct.error:
        return 0
    return total / escala if escala else 0


def da_parte(parte):
    return next((duracao(anexo) for anexo in parte.anexos if eh_video(anexo)), None)


def tem(partes):
    return any(da_parte(parte) is not None for parte in partes)


def _defeito(parte):
    video = next(filter(eh_video, parte.anexos))
    if len(parte.anexos) > 1:
        return "o vídeo precisa ir sozinho na parte dele"
    if len(video) > MAIOR:
        return "o vídeo passa de 50 MB"
    if b"avc1" not in video:
        return "o vídeo precisa ser H264"
    if not MENOS_TEMPO <= duracao(video) <= MAIS_TEMPO:
        return "o vídeo precisa ter de meio segundo a 2 min 20 s"
    return ""


def aceito(casa):
    try:
        return "video" in (casa / ACEITA).read_text(encoding="utf-8").split()
    except (OSError, UnicodeDecodeError):
        return False


def barrar(partes, liberado):
    com_video = [parte for parte in partes if da_parte(parte) is not None]
    if com_video and not liberado:
        raise site.TelaDiferente("vídeo ainda não sai pela VPS")
    if defeito := defeito_de(partes):
        raise site.TelaDiferente(defeito)


def defeito_de(partes):
    return next(filter(None, (_defeito(p) for p in partes if da_parte(p) is not None)), "")


def preparando(janela):
    return janela.locator(PREPARANDO).count() > 0


def barrar_se_preparando(janela, partes):
    if tem(partes) and preparando(janela):
        raise site.TelaDiferente("o vídeo ainda está preparando")


def esperar_o_preparo(pagina, janela, botao):
    prontas = 0
    for _ in range(ESPERA_DO_PREPARO_MS // 500):
        if janela.locator(REPETIR).count():
            raise site.TelaDiferente("o vídeo não subiu")
        prontas = prontas + 1 if botao.is_enabled() and not preparando(janela) else 0
        if prontas >= PRONTO_SEGUIDO:
            return
        pagina.wait_for_timeout(500)
    raise site.TelaDiferente("o X não terminou de preparar o vídeo a tempo")


def o_mesmo(onde, segundos):
    lidos = onde.locator("video").evaluate_all(SEGUNDOS)
    return len(lidos) == 1 and abs(lidos[0] - segundos) <= FOLGA


def no_ar(pagina, endereco, artigo, segundos):
    for _ in range(VOLTAS_NO_AR):
        pagina.goto(endereco)
        for _ in range(ESPERA_NO_AR * 2):
            if o_mesmo(pagina.locator(artigo).first, segundos):
                return True
            pagina.wait_for_timeout(500)
    return False
