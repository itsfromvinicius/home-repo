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


class Registro(unittest.TestSuite):
    def __init__(self, suite, esperados, conferencia, destino):
        super().__init__([suite])
        self.esperados = esperados
        self.conferencia = conferencia
        self.destino = destino

    def run(self, result, debug=False):
        ids = []
        iniciar = result.startTest

        def registrar(teste):
            ids.append(teste.id())
            iniciar(teste)

        result.startTest = registrar
        try:
            super().run(result, debug)
        finally:
            result.startTest = iniciar
        if self.conferencia:
            self.conferencia.debug()
        registro = {"ids": ids, "pulos": [t.id() for t, _ in result.skipped], "esperados": self.esperados}
        self.destino.write_text(json.dumps(registro), encoding="utf-8")
        return result


def load_tests(_carregador, _testes, _padrao):
    indice, total, no_x, destino = json.loads(os.environ.pop("FREIOS_NUCLEO"))
    origem = navegador if no_x else partes
    suite = origem.load_tests(None, None, None)
    esperados = sorted(t.id() for t in partes.achatar(suite)) if not indice else []
    if total == 1:
        selecionados, conferencia = suite, None
    else:
        selecionados, conferencia = partes.por_nucleo(suite, indice, total, navegador if no_x else None)
    return Registro(selecionados, esperados, conferencia, Path(destino))


def processo(raiz, indice, total, no_x):
    pasta = raiz / str(indice)
    pasta.mkdir()
    destino = pasta / "registro.json"
    ambiente = os.environ.copy()
    if total > 1 and indice >= 0:
        ambiente.update(HOME=str(pasta), TMPDIR=str(pasta))
    ambiente["FREIOS_NUCLEO"] = json.dumps([indice, total, no_x, str(destino)])
    comando = [sys.executable, "-u", "-m", "unittest", "-v", "scripts.freios.nucleos"]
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
        if not no_x and total > 1:
            registros.append(processo(Path(pasta), -1, total, no_x))
    if None in registros:
        return 1
    saida = conferir(registros)
    if no_x and saida["pulos"]:
        return 1
    if destino:
        destino.write_text(json.dumps(saida, indent=2), encoding="utf-8")
    return 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("total", type=int)
    parser.add_argument("--navegador", action="store_true")
    parser.add_argument("--registro", type=Path)
    args = parser.parse_args()
    return rodar(args.total, args.navegador, args.registro)


if __name__ == "__main__":
    sys.exit(main())
