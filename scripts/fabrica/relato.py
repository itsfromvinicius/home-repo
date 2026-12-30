import json
import os
import re
import sys
from pathlib import Path

from scripts.fabrica.entrega import Recusa, conferir_texto, exigir_sem_segredo

LIMITE = 4000
RESERVADO = re.compile(
    r"[\x00-\x08\x0b-\x1f\x7f]|<!--|@|/(?:home|Users)/|https?://|\b(?:\d{1,3}\.){3}\d{1,3}\b",
    re.IGNORECASE,
)


def conferir(texto):
    if not isinstance(texto, str) or not texto.strip() or len(texto) > LIMITE:
        return ""
    exigir_sem_segredo("relato", texto)
    conferir_texto(texto)
    if RESERVADO.search(texto.replace("\\", "/")):
        return ""
    return texto.strip()


def guardar(arquivo, saida):
    if arquivo.is_symlink() or not arquivo.is_file() or arquivo.stat().st_size > 4 * LIMITE:
        return
    texto = conferir(arquivo.read_text(encoding="utf-8"))
    if texto:
        with saida.open("a", encoding="utf-8") as destino:
            destino.write(f"relato={json.dumps(texto)}\n")


def main(comando):
    try:
        if comando == "guardar":
            guardar(
                Path(os.environ["RUNNER_TEMP"]) / "relato.txt",
                Path(os.environ["GITHUB_OUTPUT"]),
            )
        elif comando == "ler":
            sys.stdout.write(conferir(json.loads(os.environ["RELATO"])))
    except (Recusa, OSError, ValueError, RecursionError):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
