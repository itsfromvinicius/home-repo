import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from scripts.mutar import aqui, diff, relatorio, remoto


def argumentos(argv):
    parser = argparse.ArgumentParser(prog="python -m scripts.mutar", description="Mutação só nas linhas mudadas, no Actions.")
    parser.add_argument("--base", default="origin/main", help="compara com o ponto em comum com esta referência")
    parser.add_argument("--aqui", action="store_true", help="muta nesta máquina; só o Actions usa")
    parser.add_argument("--saida", help="grava o relatório em JSON (com --aqui)")
    return parser.parse_args(argv)


def executar(raiz, args, no_actions):
    if args.aqui:
        if not no_actions:
            raise remoto.Falhou("mutação não roda nesta máquina: rode sem --aqui, que o comando usa o Actions")
        dados = aqui.rodar(raiz, args.base)
        if args.saida:
            Path(args.saida).write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
        return dados
    dados, codigo = aqui.planejar(raiz, args.base)
    if not codigo or dados["problemas"]:
        return dados
    return remoto.rodar(raiz, dados["base"], remoto.Ganchos(lambda aviso: print(aviso, flush=True)))


def main(argv=None):
    args = argumentos(argv)
    try:
        raiz = Path(diff.git(Path.cwd(), "rev-parse", "--show-toplevel").strip())
        dados = executar(raiz, args, os.environ.get("GITHUB_ACTIONS") == "true")
    except remoto.Falhou as erro:
        print(f"REPROVADO: {erro}")
        return 1
    except subprocess.CalledProcessError as erro:
        print(f"REPROVADO: {' '.join(map(str, erro.cmd))} falhou: {(erro.stderr or '').strip()}")
        return 1
    except KeyboardInterrupt:
        print("interrompido: o worktree não foi tocado")
        return 130
    print(relatorio.texto(dados))
    return relatorio.codigo_de_saida(dados)


if __name__ == "__main__":
    sys.exit(main())
