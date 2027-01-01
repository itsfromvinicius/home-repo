import argparse
import importlib.util
import io
import json
import os
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))

from scripts.stress import banca, relatorio
from scripts.stress.decisoes import Decisoes
from scripts.stress.volta import Volta

TELAS = {"decisoes": Decisoes, "volta": Volta}
PEDIDO = "STRESS_PEDIDO"


def verify_home():
    caminho = RAIZ / ".agents/skills/verify-home/scripts/test_prova.py"
    ficha = importlib.util.spec_from_file_location("verify_home_prova", caminho)
    modulo = importlib.util.module_from_spec(ficha)
    ficha.loader.exec_module(modulo)
    return modulo


def ler(argumentos):
    leitor = argparse.ArgumentParser(prog="python -m scripts.stress", description="Stress de tela em navegador real.")
    leitor.add_argument("tela", choices=TELAS)
    leitor.add_argument("--caso", choices=banca.CASOS, help="roda só este caso")
    leitor.add_argument("--motor", choices=("webkit", "chromium"), default="webkit")
    leitor.add_argument("--plantar", help="planta um defeito, para provar que a ferramenta o pega")
    pedido = leitor.parse_args(argumentos)
    if pedido.plantar and pedido.plantar not in TELAS[pedido.tela].defeitos:
        leitor.error(f"{pedido.tela} aceita --plantar {', '.join(TELAS[pedido.tela].defeitos)}")
    return vars(pedido)


def montar(pedido, limitar):
    casos = [pedido["caso"]] if pedido["caso"] else banca.CASOS
    tela = TELAS[pedido["tela"]]
    return relatorio.Suite(tela(caso, largura, pedido, limitar) for largura in banca.LARGURAS for caso in casos)


def provar_sem_trava_de_processo(prova, jornada):
    pasta = Path(tempfile.mkdtemp(prefix="verify-home-"))
    print(f"Provas: {pasta}", flush=True)
    passou = prova.dirigir(pasta, jornada)
    print((pasta / "resultado.txt").read_text(encoding="utf-8"))
    sys.exit(0 if passou else 1)


def provar_com_trava_de_processo(prova, jornada):
    saida = io.StringIO()
    try:
        with redirect_stdout(saida):
            prova.main(jornada)
    finally:
        texto = saida.getvalue()
        if "\nFALTA PROVA\n" in texto:
            texto = texto.replace("FALHOU: confira Playwright, WebKit e os prints.\n", "")
        sys.stdout.write(texto)


def main():
    prova = verify_home()
    if PEDIDO not in os.environ or len(sys.argv) == 1:
        os.environ[PEDIDO] = json.dumps(ler(sys.argv[1:]))
        sys.argv = [str(Path(__file__).resolve())]
    pedido = json.loads(os.environ[PEDIDO])

    def jornada():
        return montar(pedido, prova.limitar)

    if pedido["motor"] == "chromium":
        provar_sem_trava_de_processo(prova, jornada)
    elif len(sys.argv) == 1:
        provar_com_trava_de_processo(prova, jornada)
    else:
        prova.main(jornada)


if __name__ == "__main__":
    main()
