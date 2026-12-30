import subprocess

from scripts.prova_dos_checks.formato import Inconclusivo


def git(raiz, *args):
    try:
        return subprocess.run(["git", "-C", str(raiz), *args], capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError) as erro:
        detalhe = getattr(erro, "stderr", b"") or str(erro).encode()
        raise Inconclusivo(f"git {args[0]} falhou: {detalhe.decode('utf-8', errors='replace').strip()}") from erro


def resolver(raiz, ref):
    return git(raiz, "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}").decode().strip()


def ler(raiz, commit, caminho):
    try:
        return git(raiz, "show", f"{commit}:{caminho}").decode("utf-8")
    except UnicodeDecodeError as erro:
        raise Inconclusivo(f"{caminho} não é UTF-8") from erro
