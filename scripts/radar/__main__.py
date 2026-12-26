import argparse
import json
import sys

from scripts.radar import mostrar, radar

USO = "Radar de notícias: visitar (uma visita às fontes) ou mostrar (tabela em Markdown)."


def principal():
    comandos = argparse.ArgumentParser(description=USO)
    comandos.add_argument("comando", choices=("visitar", "mostrar"))
    comandos.add_argument("--horas", type=int, default=72)
    args = comandos.parse_args()
    if args.comando == "visitar":
        sys.stdout.write(json.dumps(radar.visitar(), ensure_ascii=False) + "\n")
    else:
        sys.stdout.write(mostrar.tabela(radar.PASTA, args.horas))


if __name__ == "__main__":
    principal()
