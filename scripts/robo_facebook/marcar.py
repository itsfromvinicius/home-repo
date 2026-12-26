import subprocess
import sys
from datetime import datetime

from scripts.robo_facebook import pedido
from scripts.robo_facebook.postar import RAIZ


def _unidade(nome):
    return f"robo-facebook-post-{nome}"


def _chamar(comando):
    return subprocess.run(comando, capture_output=True, text=True, timeout=120, check=False)


def comando(nome, selo, quando):
    return [
        *("systemd-run", "--user", "--collect", "--quiet", f"--unit={_unidade(nome)}", f"--working-directory={RAIZ}"),
        *(f"--on-calendar=@{int(quando.timestamp())}", "--timer-property=AccuracySec=1s"),
        *("-p", "KillMode=mixed", "-p", "TimeoutStopSec=90"),
        *("--", sys.executable, "-m", "scripts.robo_facebook", "agora", nome, selo, "--esperar"),
    ]


def marcar(robo, nome, selo, hora):
    quando = datetime.fromisoformat(hora)
    if quando.tzinfo is None:
        raise pedido.Recusado("diga o fuso na hora, como 2026-12-27T10:00-03:00")
    if quando <= datetime.now().astimezone():
        raise pedido.Recusado("essa hora já passou")
    if pedido.selo(pedido.ler(robo.casa, nome)) != selo:
        raise pedido.Recusado("o selo não é o deste texto, público e anexos")
    feito = _chamar(comando(nome, selo, quando))
    if feito.returncode:
        raise pedido.Recusado(f"não consegui marcar: {feito.stderr.strip()}")
    return f"MARCADO: {nome} sai em {quando.isoformat()}"


def _de_pe(unidade):
    feito = _chamar(["systemctl", "--user", "show", "-p", "ActiveState", "--value", unidade])
    return feito.stdout.strip() not in {"inactive", "failed"}


def desmarcar(robo, nome):
    unidades = [f"{_unidade(nome)}.{tipo}" for tipo in ("timer", "service")]
    try:
        havia = [u for u in unidades if _de_pe(u)]
        for unidade in unidades:
            _chamar(["systemctl", "--user", "stop", unidade])
        ficou = [u for u in unidades if _de_pe(u)]
    except subprocess.TimeoutExpired:
        ficou = unidades
    if ficou:
        return f"NÃO DESMARQUEI: ainda de pé: {', '.join(ficou)}"
    if (robo.casa / "tentativas" / f"{nome}.json").exists():
        return f"PAREI, MAS PODE TER SAÍDO: {nome} já tinha começado; olhar o perfil, não repetir"
    return f"DESMARCADO: {nome}" if havia else f"NADA MARCADO: {nome}"
