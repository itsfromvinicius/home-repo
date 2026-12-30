import os
import re
import shutil
import subprocess
import tempfile

from scripts.prova_dos_checks.formato import Inconclusivo

MARCA = "passo-julgado"
DESLIGAR = "enable -n kill exec eval source . trap command builtin enable\n"
PRAZO_S = 5
ERRO_DESVIADO = re.compile(r"[<>]&|&>|\|&")
USADA = re.compile(r"(?:\$\{?#?|-v +[\"']?)([A-Za-z_]\w*)")
INDIRETA = re.compile(r"\$\{!|-v +[\"']?\$")
DO_RUNNER = re.compile(r"(?:GITHUB|RUNNER|ACTIONS)_")
ATRIBUIDA = re.compile(r"(?:^|[\s;])(?:for +)?([A-Za-z_]\w*)(?:=[^\s;]*| +in [^;\n]*)")


def _ambiente(valores, vazia):
    sistema = {"SYSTEMROOT": os.environ["SYSTEMROOT"]} if os.name == "nt" else {}
    return {"CI": "true", "GITHUB_ACTIONS": "true", **valores, "PATH": vazia, **sistema}


def conferir(roteiro, definidas):
    desde = {}
    for achado in ATRIBUIDA.finditer(roteiro):
        if not DO_RUNNER.match(achado[1]):
            desde.setdefault(achado[1], achado.end())
    desde |= dict.fromkeys(("CI", "GITHUB_ACTIONS", *definidas), 0)
    usos = USADA.finditer(roteiro)
    estranhas = sorted({uso[1] for uso in usos if uso.start() < desde.get(uso[1], len(roteiro))})
    if estranhas:
        raise Inconclusivo(f"o run usa variável que o controle não define: {', '.join(estranhas)}")
    if INDIRETA.search(roteiro):
        raise Inconclusivo("o run cita variável por nome indireto, e o controle não sabe qual")
    if ERRO_DESVIADO.search(roteiro):
        raise Inconclusivo("o run desvia a saída de erro, e o controle não veria o shell falhar")


def executar(roteiro, valores, pipefail=False):
    bash = shutil.which("bash")
    if not bash:
        raise Inconclusivo("não há bash nesta máquina para executar o passo")
    modo = ["--noprofile", "--norc", "-r", "-e", "-u", *(["-o", "pipefail"] if pipefail else [])]
    with tempfile.TemporaryDirectory() as vazia:
        try:
            resposta = subprocess.run(
                [bash, *modo, "-c", DESLIGAR + roteiro, MARCA],
                cwd=vazia,
                env=_ambiente(valores, vazia),
                capture_output=True,
                timeout=PRAZO_S,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as erro:
            raise Inconclusivo(f"o passo não terminou de executar: {type(erro).__name__}") from erro
    erros = resposta.stderr.decode("utf-8", errors="replace")
    if resposta.returncode not in (0, 1) or f"{MARCA}: " in erros:
        ultima = erros.strip().splitlines()[-1:] or ["sem mensagem"]
        raise Inconclusivo(f"o shell falhou (saída {resposta.returncode}): {ultima[0]}")
    return resposta.returncode
