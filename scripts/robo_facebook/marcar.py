import subprocess
import sys
from datetime import datetime

from scripts.robo_facebook import pedido
from scripts.robo_facebook.postar import RAIZ


def _unidade(nome):
    return f"robo-facebook-post-{nome}"


def _chamar(comando):
    return subprocess.run(comando, capture_output=True, text=True, timeout=30, check=False)


def comando(nome, selo, quando):
    return [
        *("systemd-run", "--user", "--collect", "--quiet", f"--unit={_unidade(nome)}", f"--working-directory={RAIZ}"),
        *(f"--on-calendar=@{int(quando.timestamp())}", "--timer-property=AccuracySec=1s"),
        *("--", sys.executable, "-m", "scripts.robo_facebook", "agora", nome, selo, "--esperar"),
    ]


def marcar(robo, nome, selo, hora, chamar=_chamar):
    quando = datetime.fromisoformat(hora)
    if quando.tzinfo is None:
        raise pedido.Recusado("diga o fuso na hora, como 2026-12-27T10:00-03:00")
    if quando <= datetime.now().astimezone():
        raise pedido.Recusado("essa hora já passou")
    if pedido.selo(pedido.ler(robo.casa, nome)) != selo:
        raise pedido.Recusado("o selo não é o deste texto, público e anexos")
    feito = chamar(comando(nome, selo, quando))
    if feito.returncode:
        raise pedido.Recusado(f"não consegui marcar: {feito.stderr.strip()}")
    return f"MARCADO: {nome} sai em {quando.isoformat()}"


def desmarcar(nome, chamar=_chamar):
    feito = chamar(["systemctl", "--user", "stop", f"{_unidade(nome)}.timer"])
    return f"NÃO DESMARQUEI: {feito.stderr.strip()}" if feito.returncode else f"DESMARCADO: {nome}"
