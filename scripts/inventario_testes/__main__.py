import argparse
import json
import sys
from pathlib import Path

from scripts.inventario_testes import defeitos, inventario, relatorio

RAIZ = Path(__file__).resolve().parents[2]
AMOSTRA = ["scripts/video", "scripts/posts_x/test_chegada.py"]


def main(argv=None, raiz=RAIZ):
    parser = argparse.ArgumentParser(
        prog="python -m scripts.inventario_testes",
        description="lista testes candidatos a custo sem cobertura adicional; só lê e não sugere apagar",
    )
    parser.add_argument("alvos", nargs="*", default=AMOSTRA, help="pastas ou arquivos, da raiz do repo")
    parser.add_argument("--defeitos", action="store_true", help="planta os defeitos conhecidos numa cópia temporária")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        dados = inventario.inventariar(raiz, args.alvos)
    except FileNotFoundError as erro:
        print(erro, file=sys.stderr)
        return 2
    if args.defeitos:
        dados["defeitos"] = defeitos.medir(raiz, defeitos.carregar())
    print(json.dumps(dados, ensure_ascii=False, indent=2) if args.json else relatorio.texto(dados))
    return 0


if __name__ == "__main__":
    sys.exit(main())
