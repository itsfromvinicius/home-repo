import pathlib
import re
import subprocess
import sys

USO = """Prioridade de CPU do robô do X, sem root e sem reiniciar o Chrome dele.

Uso: python -m scripts.robo_prioridade ligar | desligar | conferir
"""
PESO = 1000
NORMAL = 100
SERVICO = "robo-x-chrome.service"
UNIDADES = {
    "app-com.google.Chrome-.scope": "Scope",
    SERVICO: "Service",
    "posts-x-publicar.service": "Service",
    "x-sai-.service": "Service",
}
PASTA = pathlib.Path.home() / ".config/systemd/user"
CGROUP = pathlib.Path("/sys/fs/cgroup")
NOME = "60-prioridade-cpu.conf"


def systemctl(*args):
    return subprocess.run(["systemctl", "--user", *args], check=True, capture_output=True, text=True).stdout.strip()


def grupo_do_chrome():
    pid = systemctl("show", SERVICO, "-p", "MainPID", "--value")
    if pid in ("", "0"):
        return None
    grupo = pathlib.Path(f"/proc/{pid}/cgroup").read_text().strip().rsplit(":", 1)[-1]
    nome = grupo.rsplit("/", 1)[-1]
    if not re.fullmatch(r"app-com\.google\.Chrome-\d+\.scope", nome):
        raise SystemExit(f"grupo inesperado do Chrome do robô: {nome}")
    return grupo


def peso_real(grupo):
    return int((CGROUP / grupo.lstrip("/") / "cpu.weight").read_text())


def aplicar(peso):
    systemctl("daemon-reload")
    grupo = grupo_do_chrome()
    if grupo:
        systemctl("set-property", "--runtime", grupo.rsplit("/", 1)[-1], f"CPUWeight={peso}")
    return conferir(peso)


def ligar():
    for unidade, secao in UNIDADES.items():
        arquivo = PASTA / f"{unidade}.d" / NOME
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_text(f"[{secao}]\nCPUWeight={PESO}\n")
    return aplicar(PESO)


def desligar():
    for unidade in UNIDADES:
        arquivo = PASTA / f"{unidade}.d" / NOME
        arquivo.unlink(missing_ok=True)
        if arquivo.parent.is_dir() and not any(arquivo.parent.iterdir()):
            arquivo.parent.rmdir()
    return aplicar(NORMAL)


def conferir(esperado=PESO):
    grupo = grupo_do_chrome()
    if not grupo:
        print("o Chrome do robô está fechado; o peso vale na próxima abertura")
        return 0
    peso = peso_real(grupo)
    print(f"{grupo.rsplit('/', 1)[-1]}: cpu.weight={peso} (esperado {esperado})")
    return 0 if peso == esperado else 1


if __name__ == "__main__":
    acoes = {"ligar": ligar, "desligar": desligar, "conferir": conferir}
    if len(sys.argv) != 2 or sys.argv[1] not in acoes:
        raise SystemExit(USO)
    raise SystemExit(acoes[sys.argv[1]]())
