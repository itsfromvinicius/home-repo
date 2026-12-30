import argparse
import json
import os

from scripts.ensaio_estado import carregar_crew, marcar_pasta
from scripts.rodadas_ensaio import rodadas

USO = """Ensaio de duas rodadas GitHub -> Lavish -> recibo -> próxima pergunta, com evento e Lavish falsos
(docs/decisoes.md). Trata um evento por vez e encerra: nada fica esperando o voto."""


def argumentos(argv):
    p = argparse.ArgumentParser(prog="python -m scripts.rodadas_ensaio", description=USO)
    p.add_argument("evento", help="JSON file with one synthetic event")
    p.add_argument("--pasta", required=True, help="state folder of the rehearsal")
    return p.parse_args(argv)


def main(argv=None):
    a = argumentos(argv)
    crew = carregar_crew(os.path.abspath(a.pasta))
    marcar_pasta(crew.STATE)
    with open(a.evento, encoding="utf-8") as f:
        recibo = rodadas.processar(crew, json.load(f))
    mostrado = dict(recibo, simulado=rodadas.SIMULADO, executado=rodadas.EXECUTADO, nao_executado=rodadas.NAO_EXECUTADO)
    print(json.dumps(mostrado, ensure_ascii=False))
    return 1 if recibo["resultado"] == "recusado" else 0


if __name__ == "__main__":
    raise SystemExit(main())
