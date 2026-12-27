import argparse
import json
import sys

from scripts.radar import dados, mostrar, radar

USO = "Radar: visitar/mostrar notícias; visitar-dados/dados para gráficos."


def principal():
    comandos = argparse.ArgumentParser(description=USO)
    comandos.add_argument("comando", choices=("visitar", "mostrar", "visitar-dados", "dados"))
    comandos.add_argument("--horas", type=int, default=72)
    args = comandos.parse_args()
    if args.comando == "visitar":
        sys.stdout.write(json.dumps(radar.visitar(), ensure_ascii=False) + "\n")
    elif args.comando == "visitar-dados":
        sys.stdout.write(json.dumps(radar.visitar_dados(), ensure_ascii=False) + "\n")
    elif args.comando == "dados":
        sys.stdout.write(json.dumps(dados.lista(radar.PASTA), ensure_ascii=False) + "\n")
    else:
        sys.stdout.write(mostrar.tabela(radar.PASTA, args.horas))


if __name__ == "__main__":
    principal()
