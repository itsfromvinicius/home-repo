import re
import shutil
import subprocess
import sys
from pathlib import Path

from scripts.freios.segredo import achar_na_linha

PNG = b"\x89PNG\r\n\x1a\n"
REGISTRO = re.compile(r"(?i)veredito(?=\W{0,10}:)")


class Recusa(Exception):
    pass


def git(*args):
    comando = ["git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", *args]
    return subprocess.run(
        comando, capture_output=True, text=True, encoding="utf-8", errors="replace", check=True
    ).stdout


def exigir_sem_segredo(nome, texto):
    for linha in texto.split("\n"):
        tipo = achar_na_linha(linha)
        if tipo:
            raise Recusa(f"{nome}: parece {tipo} (o valor não é mostrado)")


def conferir_commits(base, novo):
    if subprocess.run(["git", "merge-base", "--is-ancestor", base, novo], check=False).returncode:
        raise Recusa("o agente reescreveu o histórico da branch")
    faixa = f"{base}..{novo}"
    exigir_sem_segredo("mensagens de commit", git("log", "--format=%an%n%ae%n%B", faixa))
    mudancas = git("log", "-p", "-m", "--text", "--no-ext-diff", "--no-textconv", "--format=", faixa)
    exigir_sem_segredo("commits do agente", "\n".join(linha for linha in mudancas.split("\n") if linha.startswith("+")))


def mexe_no_github(base, novo):
    return bool(git("rev-list", "--full-history", f"{base}..{novo}", "--", ".github").strip())


def limpar_texto(caminho):
    texto = caminho.read_text(encoding="utf-8", errors="replace")
    exigir_sem_segredo(caminho.name, texto)
    caminho.write_text(REGISTRO.sub("Parecer", texto), encoding="utf-8")


def guardar(pasta, base, *textos):
    pasta = Path(pasta)
    (pasta / "evidence").mkdir(parents=True)
    conferir_commits(base, "HEAD")
    if git("rev-parse", "HEAD").strip() != base:
        git("bundle", "create", str(pasta / "commits.bundle"), "HEAD", f"^{base}")
    for texto in map(Path, textos):
        if texto.is_file() and not texto.is_symlink():
            shutil.copyfile(texto, pasta / texto.name)
            limpar_texto(pasta / texto.name)
    for foto in Path("/tmp/evidence").glob("*.png"):
        if foto.is_file() and not foto.is_symlink() and foto.read_bytes().startswith(PNG):
            shutil.copyfile(foto, pasta / "evidence" / foto.name)


def receber(pasta, base, saida):
    pasta, novo = Path(pasta), base
    if (pasta / "commits.bundle").is_file():
        git("fetch", "-q", "--no-tags", str(pasta / "commits.bundle"), "HEAD")
        novo = git("rev-parse", "FETCH_HEAD").strip()
    conferir_commits(base, novo)
    recusado = mexe_no_github(base, novo)
    for texto in [*pasta.glob("*.md"), *pasta.glob("*.json")]:
        limpar_texto(texto)
    with open(saida, "a", encoding="utf-8") as arquivo:
        arquivo.write(f"head={novo}\nworkflow_refused={'true' if recusado else ''}\n")
    if recusado:
        raise Recusa("The agent changed .github, which the factory does not push.")


def texto(*caminhos):
    for caminho in map(Path, caminhos):
        limpar_texto(caminho)


PASSOS = {"guardar": guardar, "receber": receber, "texto": texto}


def main(argv):
    try:
        PASSOS[argv[0]](*argv[1:])
    except Recusa as erro:
        print(f"::error::{erro}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
