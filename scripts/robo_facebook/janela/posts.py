import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

LISTA = Path.home() / "video-dados/persona/posts/robo-pc.json"
UNIDADES = ("x-sai-*", "robo-facebook-post-*")
FOLGA = 20
LIVRE, PERTO, NAO_SEI, NO_CAMINHO = range(4)


def do_robo_do_x(agora):
    for nome, ficha in json.loads(LISTA.read_text(encoding="utf-8")).items():
        fase, quando = ficha["fase"], ficha.get("quando")
        if fase == "chamando" or (fase == "esperando" and not quando):
            yield 0, f"{nome} está saindo agora"
        elif fase in ("marcado", "esperando"):
            hora = datetime.fromisoformat(quando)
            yield (hora - agora).total_seconds() / 60, f"{nome} sai às {hora.astimezone():%H:%M}"


def _systemctl(*pedido):
    return subprocess.run(
        ["systemctl", "--user", *pedido], capture_output=True, text=True, timeout=20, check=True
    ).stdout


def armados(agora):
    timers = json.loads(_systemctl("list-timers", "-o", "json", *(f"{u}.timer" for u in UNIDADES)) or "[]")
    for timer in timers:
        if timer["next"]:
            hora = datetime.fromtimestamp(timer["next"] / 1e6).astimezone()
            yield (hora - agora).total_seconds() / 60, f"{timer['unit']} dispara às {hora:%H:%M}"
    servicos = (f"{u}.service" for u in UNIDADES)
    for linha in _systemctl(
        "list-units", "--plain", "--no-legend", "--state=active,activating", *servicos
    ).splitlines():
        yield 0, f"{linha.split()[0]} está rodando"


def olhar(limite):
    agora = datetime.now().astimezone()
    try:
        perto = sorted(p for p in (*do_robo_do_x(agora), *armados(agora)) if -FOLGA < p[0] <= limite)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as erro:
        return NAO_SEI, f"não consegui conferir os posts marcados ({type(erro).__name__})"
    if not perto:
        return LIVRE, f"nenhum post nos próximos {limite} min"
    return PERTO if perto[0][0] <= FOLGA else NO_CAMINHO, f"post marcado: {perto[0][1]}"


if __name__ == "__main__":
    codigo, dito = olhar(int(sys.argv[1]))
    sys.stdout.write(dito + "\n")
    sys.exit(codigo)
