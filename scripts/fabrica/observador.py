import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple

from scripts.fabrica import repo_de_trabalho as rt
from scripts.fabrica.entrada import gh
from scripts.fabrica.entrega import git
from scripts.fabrica.retorno import pendentes, registros_de_revisao
from scripts.fabrica.testes_do_parecer import testes


def ler(env):
    repo, numero = env["GITHUB_REPOSITORY"], env["PR_NUMBER"]
    inicial, ponta = env["HEAD_SHA"], env["LEFT_SHA"]
    caminho = f"repos/{repo}/pulls/{numero}"
    registros = pendentes(registros_de_revisao(repo, numero), inicial)
    if len(registros) != 1 or gh(caminho)["head"]["sha"] != ponta:
        raise ValueError("sem parecer ou ponta mudou")
    registro = registros[-1]
    casos, _ = testes(registro, inicial)
    dados = {
        "repo": repo,
        "pr": numero,
        "parecer": registro["id"],
        "inicial": inicial,
        "ponta": ponta,
        "execucao": env["GITHUB_RUN_ID"],
        "tentativa": env["GITHUB_RUN_ATTEMPT"],
        "texto": hashlib.sha256(registro["body"].encode()).hexdigest(),
    }
    return dados, casos


def linear(inicial, ponta):
    if inicial == ponta or not all(re.fullmatch("[0-9a-f]{40}", h) for h in (inicial, ponta)):
        return False
    pai = inicial
    for linha in git("rev-list", "--reverse", "--parents", f"{inicial}..{ponta}").splitlines():
        commit, *pais = linha.split()
        if pais != [pai]:
            return False
        pai = commit
    return pai == ponta


class Alvo(NamedTuple):
    teste: str
    origem: str
    eco: object = None


def navegadores():
    return os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or os.path.expanduser("~/.cache/ms-playwright")


def executar(head, fonte, alvo=None):
    teste, origem, eco = alvo or (None, None, None)
    programa = Path(__file__).with_name("executar_caso.py").resolve()
    with tempfile.TemporaryDirectory() as pasta:
        destino = Path(pasta, "repo")
        recibo = Path(pasta, "resultado.json")
        git("worktree", "add", "--quiet", "--detach", str(destino), head)
        try:
            if teste:
                git("-C", str(destino), "checkout", origem, "--", teste.rsplit(".", 2)[0].replace(".", "/") + ".py")
            feito = subprocess.run(
                [sys.executable, "-I", "-B", str(programa), str(recibo), *([teste] if teste else [])],
                cwd=destino,
                env={
                    "PATH": os.environ["PATH"],
                    "HOME": pasta,
                    "TMPDIR": pasta,
                    "PLAYWRIGHT_BROWSERS_PATH": navegadores(),
                },
                input=fonte.encode(),
                stdout=subprocess.DEVNULL,
                stderr=eco or subprocess.DEVNULL,
                timeout=30,
                check=False,
            )
            classe, nome, estado = json.loads(recibo.read_text(encoding="utf-8"))
            if estado == feito.returncode and estado in (10, 11):
                return (classe, nome), "passou" if estado == 10 else "asserção"
        except (subprocess.TimeoutExpired, OSError, ValueError, TypeError):
            return None, "erro"
        finally:
            git("worktree", "remove", "--force", str(destino))
    return None, "erro"


def comparar(inicial, ponta, caso):
    antes, primeiro = executar(inicial, caso)
    depois, segundo = executar(ponta, caso)
    if antes and depois and antes != depois:
        return ["erro", "erro"]
    return [primeiro, segundo]


def medir(dados, casos):
    inicial, ponta = dados["inicial"], dados["ponta"]
    if not linear(inicial, ponta):
        raise ValueError("o conserto não é uma sequência linear")
    return [None if not caso else comparar(inicial, ponta, caso) for caso in casos]


def relatar(dados, casos, resultado):
    if resultado.get("origem") != dados:
        raise ValueError("a origem mudou")
    pares = resultado["pares"]
    if not isinstance(pares, list) or len(pares) != len(casos):
        raise ValueError("faltam medições")
    verdes = sum(bool(caso) and par == ["asserção", "passou"] for caso, par in zip(casos, pares))
    total = len(casos)
    return (
        f"Informativo: parecer {dados['parecer']}, {dados['inicial']} → {dados['ponta']}, execução {dados['execucao']}. "
        f"Testes propostos: {sum(map(bool, casos))}/{total}. Asserção antes e sucesso depois: {verdes}/{total}. "
        f"Para o chief: {total - verdes}. Não autoriza mescla."
    )


def main(acao, env):
    arquivo = Path(env["RUNNER_TEMP"], "casos.json")
    if acao == "preparar":
        arquivo.write_text(json.dumps(ler(env)), encoding="utf-8")
    elif acao == "medir":
        dados, casos = json.loads(arquivo.read_text(encoding="utf-8"))
        resultado = {"origem": dados, "pares": medir(dados, casos)}
        with open(env["GITHUB_OUTPUT"], "a", encoding="utf-8") as saida:
            print("resultado=" + json.dumps(resultado), file=saida)
    elif acao == "relatar":
        texto = relatar(*ler(env), json.loads(env["RESULTADO"]))
        with open(env["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as saida:
            print(texto, file=saida)


if __name__ == "__main__":
    main(sys.argv[1], rt.entrar(os.environ))
