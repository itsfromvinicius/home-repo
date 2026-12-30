import subprocess


def systemctl(*argumentos):
    return subprocess.run(
        ["systemctl", "--user", *argumentos], check=True, capture_output=True, text=True, timeout=60
    ).stdout


def propriedades(unidade, nomes, chamar=systemctl):
    saida = chamar("show", unidade, *(f"--property={nome}" for nome in nomes))
    return dict(linha.split("=", 1) for linha in saida.splitlines() if "=" in linha)
