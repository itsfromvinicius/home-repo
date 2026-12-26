import contextlib
import subprocess
from pathlib import Path

LOGIN = Path(__file__).parent / "janela" / "login.sh"
PORTA = "http://127.0.0.1:9237"


class SemVez(RuntimeError):
    pass


def _login(acao):
    return subprocess.run([str(LOGIN), acao], capture_output=True, text=True, timeout=120, check=False)


@contextlib.contextmanager
def navegador(espera_ms):
    from playwright.sync_api import sync_playwright

    aberta = _login("abrir-porta")
    if aberta.returncode:
        raise SemVez(aberta.stdout.strip() or "o Chrome não abriu")
    try:
        with sync_playwright() as pw:
            pagina = pw.chromium.connect_over_cdp(PORTA).contexts[0].new_page()
            pagina.set_default_timeout(espera_ms)
            yield pagina
    finally:
        _login("parar")
