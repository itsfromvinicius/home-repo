import json
import os
import sys
import tempfile
from pathlib import Path
from unittest import mock

MARCA = b"faixas-de-mentira:"
IMAGEM = {
    "codec_type": "video",
    "codec_name": "h264",
    "pix_fmt": "yuv420p",
    "width": 1080,
    "height": 1350,
    "avg_frame_rate": "30/1",
}
SOM = {"codec_type": "audio", "codec_name": "aac", "profile": "LC"}
PROGRAMA = f"""#!{sys.executable} -IS
import json, sys
dados = open(sys.argv[-1], "rb").read()
pedido = sys.argv[sys.argv.index("-show_entries") + 1]
_, marca, faixas = dados.partition({MARCA!r})
faixas = json.loads(faixas) if marca else {[IMAGEM, SOM]!r}
if not faixas:
    sys.exit("Invalid data found when processing input")
if b"hvc1" in dados:
    faixas[0]["codec_name"] = "hevc"
print(json.dumps({{"streams": [{{k: v for k, v in f.items() if k in pedido}} for f in faixas]}}))
"""


def com_faixas(filme, *faixas):
    return filme + MARCA + json.dumps(faixas).encode()


def instalar(caso):
    temporaria = tempfile.TemporaryDirectory()
    caso.addCleanup(temporaria.cleanup)
    programa = Path(temporaria.name) / "ffprobe"
    programa.write_text(PROGRAMA, encoding="utf-8")
    programa.chmod(0o700)
    remendo = mock.patch.dict(os.environ, PATH=f"{temporaria.name}{os.pathsep}{os.environ['PATH']}")
    remendo.start()
    caso.addCleanup(remendo.stop)
    return programa
