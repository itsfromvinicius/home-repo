import json
import struct
import subprocess
import tempfile
from fractions import Fraction
from functools import lru_cache
from pathlib import Path

from scripts.posts_x import site
from scripts.posts_x.caminho import eh_video

ACEITA = "aceita.txt"
MAIOR = 50 * 1024 * 1024
MENOS_TEMPO, MAIS_TEMPO = 0.5, 140
MAIS_QUADROS = 60
MAIOR_PROPORCAO = 3
CORES = ("yuv420p", "yuvj420p")
PRAZO_DA_LEITURA = 30
CAMPOS = "stream=codec_type,codec_name,profile,pix_fmt,width,height,avg_frame_rate:stream_disposition=attached_pic"
LER_FAIXAS = ("ffprobe", "-v", "error", "-show_entries", CAMPOS, "-of", "json")
SEM_FERRAMENTA = "falta o ffprobe nesta máquina para conferir o vídeo"
ILEGIVEL = "não consegui ler o vídeo"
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


def _da_imagem(faixa):
    if faixa["codec_name"] != "h264":
        return "o vídeo precisa ser H264"
    if not faixa["pix_fmt"].startswith(CORES):
        return "o vídeo precisa ter cor YUV 4:2:0"
    curto, longo = sorted((faixa["width"], faixa["height"]))
    if longo > MAIOR_PROPORCAO * curto:
        return "o vídeo precisa ter proporção de 1:3 a 3:1"
    if round(Fraction(faixa["avg_frame_rate"])) > MAIS_QUADROS:
        return f"o vídeo passa de {MAIS_QUADROS} quadros por segundo"
    return ""


def _do_som(faixa):
    certo = (faixa.get("codec_name"), faixa.get("profile")) == ("aac", "LC")
    return "" if certo else "o som do vídeo precisa ser AAC LC"


def _das_faixas(faixas):
    imagens = [f for f in faixas if f["codec_type"] == "video" and not f.get("disposition", {}).get("attached_pic")]
    if not imagens:
        return ILEGIVEL
    sons = [f for f in faixas if f["codec_type"] == "audio"]
    return next(filter(None, [*map(_da_imagem, imagens), *map(_do_som, sons)]), "")


@lru_cache(maxsize=256)
def _defeito_lido(caminho, _tamanho, _mudou_em):
    try:
        lido = subprocess.run([*LER_FAIXAS, caminho], capture_output=True, timeout=PRAZO_DA_LEITURA, check=True)
        defeito = _das_faixas(json.loads(lido.stdout)["streams"])
    except (subprocess.CalledProcessError, ValueError, KeyError, ZeroDivisionError):
        return ILEGIVEL
    if not defeito and not MENOS_TEMPO <= duracao(Path(caminho).read_bytes()) <= MAIS_TEMPO:
        return "o vídeo precisa ter de meio segundo a 2 min 20 s"
    return defeito


def defeito_do_arquivo(arquivo):
    estado = arquivo.stat()
    if estado.st_size > MAIOR:
        return "o vídeo passa de 50 MB"
    try:
        return _defeito_lido(str(arquivo), estado.st_size, estado.st_mtime_ns)
    except subprocess.TimeoutExpired:
        return ILEGIVEL
    except OSError:
        return SEM_FERRAMENTA


def defeito_do_video(dados):
    with tempfile.NamedTemporaryFile(suffix=".mp4") as copia:
        copia.write(dados)
        copia.flush()
        return defeito_do_arquivo(Path(copia.name))


def _defeito(parte):
    if len(parte.anexos) > 1:
        return "o vídeo precisa ir sozinho na parte dele"
    return defeito_do_video(parte.anexos[0])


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
