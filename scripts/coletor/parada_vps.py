import subprocess

from scripts.coletor import systemd

TIMERS = ("leitor-vps.timer", "sininho-vps.timer")


def _ausente(timer):
    estado = systemd.propriedades(timer, ["LoadState", "ActiveState"])
    return estado == {"LoadState": "not-found", "ActiveState": "inactive"}


def _desligou(timer):
    try:
        systemd.systemctl("disable", "--now", timer)
    except subprocess.CalledProcessError:
        try:
            return _ausente(timer)
        except (OSError, subprocess.SubprocessError):
            return False
    except (OSError, subprocess.SubprocessError):
        return False
    return True


def desligar(avisar):
    nao_desligados = [timer for timer in TIMERS if not _desligou(timer)]
    if nao_desligados:
        avisar(f"coletor-audio: a leitura do X parou, mas não consegui desligar: {', '.join(nao_desligados)}.")
    return nao_desligados
