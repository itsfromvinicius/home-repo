import argparse
import functools
import os
import sys
from pathlib import Path

from scripts.ensaio_de_agente import agente, ensaio
from scripts.freios import saida_utf8

RAIZ = Path(__file__).resolve().parents[2]
USO = (
    "Roda os casos ligados a um prompt ou skill mudado, antes (texto da base) e depois (texto no disco), "
    "e confere as respostas por script. O agente não tem ferramenta nem credencial de publicar. "
    "Gasta cota do modelo. Saída: 0 passa, 1 falha, 2 não ensaiou, 3 inconclusivo."
)


def main(argv=None):
    analisador = argparse.ArgumentParser(prog="python -m scripts.ensaio_de_agente", description=USO)
    analisador.add_argument("arquivos", nargs="+", help="prompt, SKILL.md ou pasta da skill, a partir da raiz")
    analisador.add_argument("--base", default="origin/main", help="de onde vem o texto de antes")
    args = analisador.parse_args(argv)
    agir = functools.partial(agente.chamar, ambiente=dict(os.environ))
    return ensaio.ensaiar(ensaio.Pedido(RAIZ, args.arquivos, args.base), agir, sys.stdout)


if __name__ == "__main__":
    saida_utf8.configurar()
    sys.exit(main())
