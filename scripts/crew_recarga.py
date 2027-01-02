import glob
import os

Fail = None
crew = None

FORA_DA_PASTA = (
    os.path.join("video", "revisar", "sem_conferir.py"),
    os.path.join("fabrica", "painel_da_volta.py"),
    os.path.join("fabrica", "paradas_do_dono.py"),
    os.path.join("fabrica", "pergunta_do_dono.py"),
    os.path.join("fabrica", "motivos_da_volta.py"),
    os.path.join("fabrica", "recibo.py"),
    os.path.join("fabrica", "porteiro.py"),
    os.path.join("fabrica", "liberacao.py"),
    os.path.join("fabrica", "divisao.py"),
    os.path.join("fabrica", "sintese_mapa.py"),
    os.path.join("freios", "registro_texto.py"),
    os.path.join("freios", "github_api.py"),
)
PASTA = os.path.dirname(os.path.abspath(__file__))


def carimbos():
    marcas = {}
    for caminho in [*glob.glob(os.path.join(PASTA, "*.py")), *(os.path.join(PASTA, nome) for nome in FORA_DA_PASTA)]:
        if os.path.basename(caminho).startswith("test_"):
            continue
        try:
            arquivo = os.stat(caminho)
        except OSError:
            continue
        marcas[caminho] = (arquivo.st_mtime_ns, arquivo.st_size)
    return marcas
