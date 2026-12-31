import os
import subprocess
import sys
from pathlib import Path

COPIA = Path("/var/lib/fabrica-base")


def pode_alterar(caminho):
    return os.access(caminho, os.W_OK) or caminho.lstat().st_uid == os.getuid()


def falhar(erro):
    raise erro


def alteravel(copia, pode=pode_alterar):
    if copia != copia.resolve():
        return copia
    for raiz, pastas, arquivos in os.walk(copia, onerror=falhar):
        for caminho in (Path(raiz), *(Path(raiz, nome) for nome in pastas + arquivos)):
            if caminho.is_symlink() or pode(caminho):
                return caminho
    return next((pasta for pasta in copia.parents if pode(pasta)), None)


def selar(ref, copia=COPIA):
    arquivo = subprocess.run(["git", "archive", ref, "scripts"], check=True, capture_output=True).stdout
    subprocess.run(["sudo", "mkdir", str(copia)], check=True)
    subprocess.run(["sudo", "tar", "-x", "--no-same-owner", "-C", str(copia)], input=arquivo, check=True)
    subprocess.run(["sudo", "chmod", "-R", "u=rwX,go=rX", str(copia)], check=True)
    caminho = alteravel(copia)
    if caminho:
        sys.exit(f"::error::A cópia dos scripts não está protegida: {caminho}")


if __name__ == "__main__":
    selar(sys.argv[1])
