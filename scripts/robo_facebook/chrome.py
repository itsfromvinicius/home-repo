import contextlib
import os
import signal
import subprocess
from pathlib import Path

LOGIN = Path(__file__).parent / "janela" / "login.sh"
PORTAS = {"facebook": "http://127.0.0.1:9237", "tiktok": "http://127.0.0.1:9238"}


class SemVez(RuntimeError):
    pass


def _login(rede, acao):
    return subprocess.run([str(LOGIN), rede, acao], capture_output=True, text=True, timeout=180, check=False)


@contextlib.contextmanager
def _fecha_se_mandarem_parar(rede):
    def largar(sinal, _):
        try:
            _login(rede, "fechar-porta")
        finally:
            os._exit(128 + sinal)

    antes = signal.signal(signal.SIGTERM, largar)
    try:
        yield
    finally:
        signal.signal(signal.SIGTERM, antes)


@contextlib.contextmanager
def navegador(espera_ms, rede="facebook"):
    from playwright.sync_api import sync_playwright

    porta = PORTAS[rede]
    with _fecha_se_mandarem_parar(rede):
        aberta = _login(rede, "abrir-porta")
        if aberta.returncode:
            raise SemVez(aberta.stdout.strip() or "o Chrome não abriu")
        try:
            with sync_playwright() as pw:
                pagina = pw.chromium.connect_over_cdp(porta).contexts[0].new_page()
                pagina.set_default_timeout(espera_ms)
                yield pagina
        finally:
            _login(rede, "fechar-porta")
