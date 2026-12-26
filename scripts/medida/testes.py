import argparse
import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path

from scripts.freios import partes


def nome_do_teste(teste):
    if callable(teste.id):
        return teste.id()
    return type(teste).id(teste)


class Resultado(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.tempos = {}
        self._inicio = 0.0

    def startTest(self, test):
        self._inicio = time.perf_counter()
        super().startTest(test)

    def stopTest(self, test):
        self.tempos[nome_do_teste(test)] = round(time.perf_counter() - self._inicio, 4)
        super().stopTest(test)


def uma_rodada(saida):
    inicio = time.perf_counter()
    suite = partes.load_tests(None, None, None)
    descoberta = time.perf_counter() - inicio
    da_suite = [nome_do_teste(teste) for teste in partes.achatar(suite)]
    inicio = time.perf_counter()
    resultado = unittest.TextTestRunner(stream=sys.stderr, resultclass=Resultado).run(suite)
    dados = {
        "descoberta": round(descoberta, 2),
        "execucao": round(time.perf_counter() - inicio, 2),
        "suite": da_suite,
        "tempos": resultado.tempos,
        "pulados": {nome_do_teste(teste): motivo for teste, motivo in resultado.skipped},
        "falhas": [nome_do_teste(teste) for teste, _ in resultado.failures + resultado.errors],
        "carga": round(os.getloadavg()[0], 2),
    }
    Path(saida).write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")


def main():
    analisador = argparse.ArgumentParser()
    analisador.add_argument("--rodadas", type=int, default=5)
    analisador.add_argument("--saida", required=True)
    analisador.add_argument("--uma", action="store_true")
    args = analisador.parse_args()
    if args.uma:
        uma_rodada(args.saida)
        return
    rodadas = []
    for numero in range(args.rodadas):
        parcial = f"{args.saida}.{numero}"
        subprocess.run([sys.executable, "-m", "scripts.medida.testes", "--uma", "--saida", parcial], check=True)
        rodadas.append(json.loads(Path(parcial).read_text(encoding="utf-8")))
        Path(parcial).unlink()
    medida = {"parte": os.environ["PARTE"], "processadores": os.cpu_count(), "rodadas": rodadas}
    Path(args.saida).write_text(json.dumps(medida, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
