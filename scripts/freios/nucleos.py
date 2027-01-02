import argparse
import json
import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from scripts.freios import navegador, partes


class Registro(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.ids = []

    def startTest(self, test):
        self.ids.append(test.id())
        super().startTest(test)


def executar(indice, total, no_x, destino):
    origem = navegador if no_x else partes
    suite = origem.load_tests(None, None, None)
    esperados = sorted(t.id() for t in partes.achatar(suite)) if not indice else []
    if total == 1:
        selecionados, conferencia = suite, None
    else:
        selecionados, conferencia = partes.por_nucleo(suite, indice, total, navegador if no_x else None)
    resultado = unittest.TextTestRunner(verbosity=2, resultclass=Registro).run(selecionados)
    if conferencia:
        conferencia.debug()
    if not resultado.wasSuccessful() or (no_x and resultado.skipped):
        return 1
    registro = {"ids": resultado.ids, "pulos": [t.id() for t, _ in resultado.skipped], "esperados": esperados}
    destino.write_text(json.dumps(registro), encoding="utf-8")
    return 0


def processo(raiz, indice, total, no_x):
    pasta = raiz / str(indice)
    pasta.mkdir()
    destino = pasta / "registro.json"
    ambiente = dict(os.environ, HOME=str(pasta), TMPDIR=str(pasta))
    comando = [sys.executable, "-u", "-m", "scripts.freios.nucleos", str(total), "--filho", str(indice), str(destino)]
    if no_x:
        comando.append("--navegador")
    feito = subprocess.run(comando, env=ambiente, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
    sys.stderr.write(feito.stdout.decode(errors="replace"))
    if feito.returncode or not destino.exists():
        print(f"Processo {indice} não terminou os testes (código {feito.returncode})", file=sys.stderr)
        return None
    return json.loads(destino.read_text(encoding="utf-8"))


def conferir(registros):
    saida = {chave: sorted(item for r in registros for item in r[chave]) for chave in ("ids", "pulos")}
    if saida["ids"] != registros[0]["esperados"]:
        from collections import Counter

        previstos = Counter(registros[0]["esperados"])
        rodados = Counter(saida["ids"])
        raise ValueError(f"Testes ausentes: {previstos - rodados}; extras: {rodados - previstos}")
    print(f"{len(saida['ids'])} testes conferidos, {len(saida['pulos'])} pulos")
    return saida


def rodar(total, no_x, destino):
    with tempfile.TemporaryDirectory() as pasta, ThreadPoolExecutor(max_workers=total) as fila:
        registros = list(fila.map(lambda i: processo(Path(pasta), i, total, no_x), range(total)))
    if None in registros:
        return 1
    saida = conferir(registros)
    if destino:
        destino.write_text(json.dumps(saida, indent=2), encoding="utf-8")
    return 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("total", type=int)
    parser.add_argument("--filho", nargs=2)
    parser.add_argument("--navegador", action="store_true")
    parser.add_argument("--registro", type=Path)
    args = parser.parse_args()
    if args.filho:
        indice, destino = args.filho
        return executar(int(indice), args.total, args.navegador, Path(destino))
    return rodar(args.total, args.navegador, args.registro)


if __name__ == "__main__":
    sys.exit(main())
