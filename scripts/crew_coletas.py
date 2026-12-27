import os
import pathlib
import subprocess
import sys

Fail = None
crew = None

USO = """Prioridade de CPU das coletas e do app de posts, sem root e sem reiniciar nada.

Uso: python -m scripts.crew_coletas ligar | desligar | conferir
"""
PESO = 500
COLETAS = (
    "coletor-diario.service",
    "coletor-seu-dia.service",
    "coletor-x-trinta.service",
    "radar.service",
    "whatsapp-web-diario.service",
    "whatsapp-web-pendentes.service",
)
APP = ("meus-posts.service", "posts-x-na-mao.service")
JANELAS = ("whatsapp-web-sessao.service",)
COM_PESO = (*COLETAS, *JANELAS, *APP)
POSTS = ("posts-x-publicar.service", "x-sai-*.service")
RODANDO = "--state=activating,active,reloading,deactivating"
PASTA = pathlib.Path.home() / ".config/systemd/user"
NOME = "60-prioridade-cpu.conf"
CGROUP = pathlib.Path("/sys/fs/cgroup")
MEU_GRUPO = pathlib.Path("/proc/self/cgroup")
TRAVAS = pathlib.Path("/proc/locks")
TRAVA_DO_CHROME = pathlib.Path.home() / ".local/state/robo-vps/chrome.lock"


def systemctl(*args):
    return subprocess.run(
        ["systemctl", "--user", *args], check=True, capture_output=True, text=True, timeout=30
    ).stdout.strip()


def chrome_do_robo_em_uso():
    try:
        arquivo = TRAVA_DO_CHROME.stat()
        presas = TRAVAS.read_text(encoding="utf-8")
    except OSError:
        return False
    return f" {os.major(arquivo.st_dev):02x}:{os.minor(arquivo.st_dev):02x}:{arquivo.st_ino} " in presas


def em_andamento():
    try:
        linhas = systemctl("list-units", "--plain", "--no-legend", "--full", RODANDO, *COLETAS, *POSTS).splitlines()
        meu = MEU_GRUPO.read_text(encoding="utf-8")
    except (OSError, subprocess.SubprocessError):
        return []
    unidades = [linha.split()[0] for linha in linhas if linha.strip()]
    return [nome for nome in unidades if f"/{nome}" not in meu] + (
        ["Chrome do robô"] if chrome_do_robo_em_uso() else []
    )


def ligar():
    for unidade in COM_PESO:
        arquivo = PASTA / f"{unidade}.d" / NOME
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_text(f"[Service]\nCPUWeight={PESO}\n", encoding="utf-8")
    systemctl("daemon-reload")
    return conferir()


def desligar():
    for unidade in COM_PESO:
        arquivo = PASTA / f"{unidade}.d" / NOME
        arquivo.unlink(missing_ok=True)
        if arquivo.parent.is_dir() and not any(arquivo.parent.iterdir()):
            arquivo.parent.rmdir()
    systemctl("daemon-reload")
    print("as coletas e o app voltaram ao peso normal")
    return 0


def peso_de(unidade):
    grupo = systemctl("show", unidade, "-p", "ControlGroup", "--value")
    arquivo = CGROUP / grupo.lstrip("/") / "cpu.weight"
    if grupo and arquivo.is_file():
        return "ligado agora", arquivo.read_text(encoding="utf-8").strip()
    if systemctl("show", unidade, "-p", "LoadState", "--value") == "not-found":
        guardado = PASTA / f"{unidade}.d" / NOME
        texto = guardado.read_text(encoding="utf-8") if guardado.is_file() else ""
        return "quando abrir", texto.strip().rpartition("=")[2] or "normal"
    return "na próxima vez", systemctl("show", unidade, "-p", "CPUWeight", "--value")


def conferir():
    certos = True
    for unidade in COM_PESO:
        quando, peso = peso_de(unidade)
        certos = certos and peso == str(PESO)
        print(f"{unidade}: peso {peso}, {quando} (esperado {PESO})")
    return 0 if certos else 1


if __name__ == "__main__":
    acoes = {"ligar": ligar, "desligar": desligar, "conferir": conferir}
    if len(sys.argv) != 2 or sys.argv[1] not in acoes:
        raise SystemExit(USO)
    raise SystemExit(acoes[sys.argv[1]]())
