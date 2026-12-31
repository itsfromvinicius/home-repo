import os
import re
import subprocess
import sys
from pathlib import Path

LIMITE = 16000
PRAZO = 180
COMMIT = r"[0-9a-f]{8,40}"
TESTE = r"scripts(?:\.[A-Za-z0-9_]+)+"


class Falta(Exception):
    pass


def declaracao(texto):
    commits = set(re.findall(rf"(?m)^Já resolvido: `?({COMMIT})`?[ \t\r]*$", texto))
    testes = re.findall(rf"(?m)^Teste: `?({TESTE})`?[ \t\r]*$", texto)
    return " ".join([*commits, *dict.fromkeys(testes)]) if len(commits) == 1 else ""


def declarar(arquivo, saida):
    if arquivo.is_symlink() or not arquivo.is_file() or arquivo.stat().st_size > LIMITE:
        return False
    dita = declaracao(arquivo.read_text(encoding="utf-8"))
    if dita:
        with saida.open("a", encoding="utf-8") as destino:
            destino.write(f"ja_na_main={dita}\n")
    return bool(dita)


def na_main(commit):
    if not re.fullmatch(COMMIT, commit):
        raise Falta("a declaração não traz um commit válido")
    if subprocess.run(
        ["git", "merge-base", "--is-ancestor", commit, "HEAD"], capture_output=True, check=False
    ).returncode:
        raise Falta(f"o commit `{commit}` não está na main")
    return subprocess.check_output(["git", "rev-parse", f"{commit}^{{commit}}"], text=True).strip()


def passam(testes):
    if not testes or not all(re.fullmatch(TESTE, nome) for nome in testes):
        raise Falta("falta dizer qual teste da main prova o conserto")
    nomes = ", ".join(f"`{nome}`" for nome in testes)
    ambiente = {nome: valor for nome, valor in os.environ.items() if not nome.startswith("GITHUB_")}
    comando = [sys.executable, "-m", "unittest", *testes]
    try:
        feito = subprocess.run(comando, env=ambiente, capture_output=True, text=True, timeout=PRAZO, check=False)
    except subprocess.TimeoutExpired as erro:
        raise Falta(f"{nomes} não terminou em {PRAZO} s na main") from erro
    print(feito.stderr[-4000:])
    rodados = re.search(r"(?m)^Ran ([0-9]+) test", feito.stderr)
    pulados = re.search(r"skipped=([0-9]+)", feito.stderr.rpartition("\nRan ")[2])
    total = int(rodados[1]) - int(pulados[1] if pulados else 0) if rodados else 0
    if feito.returncode or total < 1:
        raise Falta(f"{nomes} não passa na main")
    return f"rodou {nomes} na main: {total} passaram"


def conferir(dita, repositorio):
    commit, *testes = dita.split() or [""]
    inteiro = na_main(commit)
    resultado = passam(testes)
    url = f"https://github.com/{repositorio}/commit/{inteiro}"
    return f"Já resolvido na main por {url}. A Fábrica conferiu que o commit está na main e {resultado}."


def main(comando):
    saida = Path(os.environ["GITHUB_OUTPUT"])
    if comando == "declarar":
        try:
            return 0 if declarar(Path(os.environ["RUNNER_TEMP"]) / "relato.txt", saida) else 1
        except (OSError, ValueError):
            return 1
    try:
        linha, codigo = f"prova={conferir(os.environ['RESOLVIDO'], os.environ['GH_REPO'])}\n", 0
    except Falta as falta:
        linha, codigo = f"falta={falta}\n", 1
    print(linha)
    with saida.open("a", encoding="utf-8") as destino:
        destino.write(linha)
    return codigo


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
