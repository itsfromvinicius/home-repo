import fcntl
import subprocess
import time

SEGURAR = 35
RESPIRO = 5
ESPERA_DO_POST = 1200


def sistema(*comando):
    ordem = ["systemctl", "--user", *comando, "robo-x-chrome.service"]
    return subprocess.run(ordem, capture_output=True, text=True, timeout=20, check=True).stdout.strip()


class Posse:
    def __init__(self, caminho, dormir, servico=sistema):
        self.caminho, self.dormir, self.servico = caminho, dormir, servico
        self.arquivo, self.gelado, self.desde = None, False, 0.0

    def pegar(self):
        self.caminho.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        arquivo = open(self.caminho, "a", encoding="utf-8")  # noqa: SIM115
        try:
            fcntl.flock(arquivo, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.desde = time.monotonic()
            self.gelado = self.servico("show", "--property=FreezerState", "--value") == "frozen"
            if self.gelado:
                self.servico("thaw")
        except BlockingIOError:
            arquivo.close()
            return False
        except BaseException:
            arquivo.close()
            raise
        self.arquivo = arquivo
        return True

    def largar(self):
        if self.arquivo is None:
            return
        try:
            if self.gelado:
                self.servico("freeze")
        finally:
            self.arquivo.close()
            self.arquivo = None

    def respirar(self, limite=SEGURAR):
        if time.monotonic() - self.desde < limite:
            return True
        self.largar()
        for _ in range(ESPERA_DO_POST // RESPIRO):
            self.dormir(RESPIRO)
            if self.pegar():
                return True
        return False
