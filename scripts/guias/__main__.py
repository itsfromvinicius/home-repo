import argparse
import json
import sys

from scripts.guias.arvore import Falha
from scripts.guias.selecao import GUIAS, selecionar


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m scripts.guias",
        description="Aponta quais guias de verificação conferir por causa do diff. Só lê o git; não chama modelo.",
    )
    parser.add_argument("--base", default="origin/main", help="compara a partir do ponto em que a branch saiu daqui")
    parser.add_argument("--cabeca", default="HEAD", help="o commit com a mudança e os guias")
    parser.add_argument("--raiz", default=".", help="raiz do repositório")
    parser.add_argument("--guias", default=GUIAS, help="pasta dos guias, relativa à raiz")
    args = parser.parse_args(argv)
    try:
        saida = selecionar(args.raiz, args.base, args.cabeca, args.guias)
    except Falha as erro:
        sys.stderr.write(f"guias: {erro}\n")
        return 2
    sys.stdout.write(json.dumps(saida, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
