import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path


def limitar(contexto, origem, erros):
    def conferir(rota):
        url = rota.request.url
        if url.startswith(origem + "/"):
            rota.continue_()
        else:
            erros.append(f"Fora da cópia: {url}")
            rota.abort()

    contexto.route("**/*", conferir)


def dirigir(pasta, jornada):
    sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
    os.environ.update(FOTOS_DA_TELA=str(pasta), CREW_STATE_DIR=str(pasta))
    with (pasta / "resultado.txt").open("w", encoding="utf-8") as registro:
        with redirect_stdout(registro), redirect_stderr(registro):
            resultado = unittest.TextTestRunner(verbosity=2).run(jornada())
    return resultado.wasSuccessful() and not resultado.skipped and any(pasta.glob("*.png"))


def provar():
    pasta = Path(tempfile.mkdtemp(prefix="verify-home-"))
    sys.stdout.write(f"Provas: {pasta}\n")
    sys.stdout.flush()
    rede = pasta / "rede-negada.txt"
    with tempfile.TemporaryDirectory() as tmp:
        so = Path(tmp) / "loopback.so"
        fonte = Path(__file__).with_name("loopback.c")
        subprocess.run(["gcc", "-shared", "-fPIC", fonte, "-ldl", "-o", so], check=True)
        preload = f"{so}:{os.environ.get('LD_PRELOAD', '')}"
        env = dict(os.environ, LD_PRELOAD=preload, VERIFY_HOME_REDE=str(rede))
        filho = subprocess.run([sys.executable, "-I", sys.argv[0], str(pasta)], env=env)
    with (pasta / "resultado.txt").open("a", encoding="utf-8") as registro:
        if rede.exists():
            registro.write("FALHOU: tentativa fora do loopback " + rede.read_text(encoding="utf-8"))
        if filho.returncode:
            registro.write("FALHOU: confira Playwright, WebKit e os prints.\n")
    sys.stdout.write((pasta / "resultado.txt").read_text(encoding="utf-8"))
    return not filho.returncode and not rede.exists()


def main(jornada):
    if len(sys.argv) == 1:
        sys.exit(0 if provar() else 1)
    if "loopback.so" not in Path("/proc/self/maps").read_text():
        sys.exit("FALHOU: proteção de rede não carregada")
    sys.exit(0 if dirigir(Path(sys.argv[1]), jornada) else 1)
