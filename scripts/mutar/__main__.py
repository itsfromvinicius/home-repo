import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from scripts.mutar import aqui, diff, fatias, relatorio, remoto


def argumentos(argv):
    parser = argparse.ArgumentParser(
        prog="python -m scripts.mutar", description="Mutação só nas linhas mudadas, no Actions."
    )
    parser.add_argument("--base", default="origin/main", help="compara com o ponto em comum com esta referência")
    parser.add_argument("--aqui", action="store_true", help="muta nesta máquina; só o Actions usa")
    parser.add_argument("--saida", help="grava o relatório em JSON (com --aqui)")
    parser.add_argument("--prazo", type=int, help=f"segundos até entregar o parcial, no máximo {aqui.PRAZO_S}")
    parser.add_argument("--processos", type=int, help="mutantes ao mesmo tempo (padrão: os núcleos do runner)")
    parser.add_argument("--maquinas", type=int, help=f"máquinas do Actions (padrão: pelo tamanho, até {fatias.MAXIMO})")
    parser.add_argument("--fatia", default="0/1", help="K/N: a parte dos mutantes desta máquina (com --aqui)")
    parser.add_argument("--juntar", help="pasta com os relatórios das máquinas; só o Actions usa")
    return parser.parse_args(argv)


def _gravar(args, dados):
    if args.saida:
        Path(args.saida).write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
    return dados


def executar(raiz, args, no_actions):
    if args.juntar:
        return _gravar(args, fatias.juntar(raiz, args.base, args.juntar, args.maquinas or 1))
    if args.aqui:
        if not no_actions:
            raise remoto.Falhou("mutação não roda nesta máquina: rode sem --aqui, que o comando usa o Actions")
        prazo_s = min(args.prazo or aqui.PRAZO_S, aqui.PRAZO_S)
        try:
            fatia = tuple(int(parte) for parte in args.fatia.split("/"))
            limites = aqui.Limites(prazo_s, args.processos, fatia=fatia)
        except ValueError as erro:
            raise remoto.Falhou(f"fatia inválida: {args.fatia}") from erro
        return _gravar(args, aqui.rodar(raiz, args.base, limites=limites))
    dados, codigo = aqui.planejar(raiz, args.base)
    if not codigo or dados["problemas"]:
        return dados
    opcoes = [f"--{nome} {valor}" for nome, valor in (("prazo", args.prazo), ("processos", args.processos)) if valor]
    ganchos = remoto.Ganchos(lambda aviso: print(aviso, flush=True))
    return remoto.rodar(
        raiz, dados["base"], ganchos, remoto.Ajustes(" ".join(opcoes), args.maquinas or fatias.quantas_maquinas(codigo))
    )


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
