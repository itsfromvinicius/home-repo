import argparse
import subprocess
import sys

from scripts.fabrica.entrada import execucoes_de_hoje
from scripts.fabrica.porteiro import LIGADA, numero_do_teto
from scripts.freios.de_fora import DONO_DA_FABRICA

VARIAVEL, TETO = "FABRICA_AGENTES", "FABRICA_TETO"


def ler(repo, nome):
    feito = subprocess.run(["gh", "api", f"repos/{repo}/actions/variables/{nome}", "--jq", ".value"], capture_output=True, text=True, check=False)
    if feito.returncode and "HTTP 404" not in feito.stderr:
        raise SystemExit(f"não consegui ler {nome}: {feito.stderr.strip()}")
    return "" if feito.returncode else feito.stdout.strip()


def gravar(repo, valor):
    subprocess.run(["gh", "variable", "set", VARIAVEL, "--repo", repo, "--body", valor], check=True)


def estado(repo):
    ligada = ler(repo, VARIAVEL) == LIGADA
    teto = numero_do_teto(ler(repo, TETO))
    return f"{repo}: agentes {'ligados' if ligada else 'desligados'}; hoje rodaram {execucoes_de_hoje(repo)} de {teto}."


def main(argv=None):
    analisador = argparse.ArgumentParser(prog="python3 -m scripts.fabrica.agentes", description="Liga, desliga e mostra os agentes por etiqueta.")
    analisador.add_argument("comando", choices=("liga", "desliga", "estado"))
    analisador.add_argument("--repo", default=DONO_DA_FABRICA)
    args = analisador.parse_args(argv)
    if args.comando != "estado":
        gravar(args.repo, LIGADA if args.comando == "liga" else "desligada")
    print(estado(args.repo))
    return 0


if __name__ == "__main__":
    sys.exit(main())
