import subprocess

TIMERS = ("leitor-vps.timer", "sininho-vps.timer")


def _systemctl(*args):
    return subprocess.run(["systemctl", "--user", *args], check=True, capture_output=True, text=True, timeout=30).stdout


def _ausente(timer):
    estado = _systemctl("show", timer, "--property=LoadState,ActiveState").splitlines()
    return {"LoadState=not-found", "ActiveState=inactive"} <= set(estado)


def _desligou(timer):
    try:
        _systemctl("disable", "--now", timer)
    except subprocess.CalledProcessError:
        try:
            return _ausente(timer)
        except (OSError, subprocess.SubprocessError):
            return False
    except (OSError, subprocess.SubprocessError):
        return False
    return True


def desligar(avisar):
    ligados = [timer for timer in TIMERS if not _desligou(timer)]
    if ligados:
        avisar(f"coletor-audio: a leitura do X parou, mas não consegui desligar: {', '.join(ligados)}.")
    return ligados
