import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from scripts.fabrica import repo_de_trabalho as rt
from scripts.fabrica.achado import arquivos_do_onde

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
    if subprocess.run(["git", "merge-base", "--is-ancestor", commit, "HEAD"], check=False).returncode:
        raise Falta(f"o commit `{commit}` não está na main")
    return subprocess.check_output(["git", "rev-parse", f"{commit}^{{commit}}"], text=True).strip()


def mexe_no_onde(commit, onde):
    if subprocess.run(
        ["git", "rev-parse", "-q", "--verify", f"{commit}^"], capture_output=True, check=False
    ).returncode:
        raise Falta(f"o commit `{commit[:8]}` não tem commit anterior, então não há como ver o que ele consertou")
    if not onde:
        return
    comando = ["git", "diff", "--name-only", "--no-renames", "--diff-filter=MD", "-z", f"{commit}^", commit]
    if set(onde).isdisjoint(subprocess.check_output(comando, text=True).split("\0")):
        nomes = ", ".join(f"`{nome}`" for nome in onde)
        raise Falta(f"o commit `{commit[:8]}` não altera o arquivo do `Onde:` ({nomes})")


def rodar(testes, pasta, fim):
    ambiente = {nome: valor for nome, valor in os.environ.items() if not nome.startswith("GITHUB_")}
    comando = [sys.executable, "-m", "unittest", *testes]
    resta = fim - time.monotonic()
    try:
        feito = subprocess.run(
            comando, cwd=pasta, env=ambiente, capture_output=True, text=True, timeout=resta, check=False
        )
    except subprocess.TimeoutExpired as erro:
        nomes = ", ".join(f"`{nome}`" for nome in testes)
        raise Falta(f"{nomes} não terminou em {PRAZO} s, somadas as rodadas") from erro
    print(feito.stderr)
    return feito


def passaram(feito):
    rodados = re.search(r"(?m)^Ran ([0-9]+) test", feito.stderr)
    pulados = re.search(r"skipped=([0-9]+)", feito.stderr.rpartition("\nRan ")[2])
    if feito.returncode or not rodados:
        return 0
    return int(rodados[1]) - int(pulados[1] if pulados else 0)


def arquivo_do_teste(versoes, nome):
    partes = nome.split(".")
    for tamanho in range(len(partes), 1, -1):
        caminho = "/".join(partes[:tamanho]) + ".py"
        for versao in versoes:
            lido = subprocess.run(["git", "show", f"{versao}:{caminho}"], capture_output=True, check=False)
            if not lido.returncode:
                return caminho, lido.stdout
    return None


def arvore(versao, pasta, provas):
    subprocess.run(["git", "clone", "-q", "--shared", "--no-checkout", ".", str(pasta)], check=True)
    subprocess.run(["git", "-C", str(pasta), "checkout", "-q", "--detach", versao], check=True)
    for caminho, texto in provas:
        (pasta / caminho).parent.mkdir(parents=True, exist_ok=True)
        (pasta / caminho).write_bytes(texto)
    return pasta


def motivo_da_recusa(commit, testes, provas, fim):
    nomes = ", ".join(f"`{nome}`" for nome in testes)
    anterior = subprocess.check_output(["git", "rev-parse", f"{commit}^"], text=True).strip()
    with tempfile.TemporaryDirectory() as temporaria:
        com = arvore(commit, Path(temporaria) / "com", provas)
        if not passaram(rodar(testes, com, fim)):
            return f"{nomes} não passa no commit `{commit[:8]}`"
        sem = arvore(anterior, Path(temporaria) / "sem", provas)
        if not rodar(testes, sem, fim).returncode:
            return f"{nomes} passa também sem o commit `{commit[:8]}`, então não prova que ele consertou o defeito"
    return ""


def so_passa_com_o_commit(commit, testes, fim):
    do_commit, da_main = (
        [prova for nome in testes if (prova := arquivo_do_teste(versoes, nome))]
        for versoes in ((commit, "HEAD"), ("HEAD",))
    )
    motivo = motivo_da_recusa(commit, testes, do_commit, fim)
    if motivo and (da_main == do_commit or motivo_da_recusa(commit, testes, da_main, fim)):
        raise Falta(motivo)


def passam(commit, testes):
    if not testes or not all(re.fullmatch(TESTE, nome) for nome in testes):
        raise Falta("falta dizer qual teste da main prova o conserto")
    nomes = ", ".join(f"`{nome}`" for nome in testes)
    fim = time.monotonic() + PRAZO
    total = passaram(rodar(testes, None, fim))
    if not total:
        raise Falta(f"{nomes} não passa na main")
    so_passa_com_o_commit(commit, testes, fim)
    return f"rodou {nomes} na main: {total} passaram"


def conferir(dita, repositorio, onde=()):
    commit, *testes = dita.split() or [""]
    inteiro = na_main(commit)
    mexe_no_onde(inteiro, onde)
    resultado = passam(inteiro, testes)
    url = f"https://github.com/{repositorio}/commit/{inteiro}"
    return f"Já resolvido na main por {url}. A Fábrica conferiu que o commit está na main, {resultado} e falha sem o commit."


def onde_do_evento(arquivo):
    if not arquivo:
        return []
    issue = json.loads(Path(arquivo).read_text(encoding="utf-8")).get("issue") or {}
    return arquivos_do_onde(issue.get("body") or "")


def main(comando):
    saida = Path(os.environ["GITHUB_OUTPUT"])
    if comando == "declarar":
        try:
            return 0 if declarar(Path(os.environ["RUNNER_TEMP"]) / "relato.txt", saida) else 1
        except (OSError, ValueError):
            return 1
    try:
        onde = onde_do_evento(os.environ.get("GITHUB_EVENT_PATH"))
        linha, codigo = f"prova={conferir(os.environ['RESOLVIDO'], os.environ['GH_REPO'], onde)}\n", 0
    except Falta as falta:
        linha, codigo = f"falta={falta}\n", 1
    print(linha)
    with saida.open("a", encoding="utf-8") as destino:
        destino.write(linha)
    return codigo


if __name__ == "__main__":
    rt.entrar(os.environ)
    sys.exit(main(sys.argv[1]))
