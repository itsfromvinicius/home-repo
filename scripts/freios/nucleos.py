import json
import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from scripts.freios import partes


class Registro(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.ids = []

    def startTest(self, test):
        self.ids.append(test.id())
        super().startTest(test)


def executar(indice, total, destino):
    suite = partes.load_tests(None, None, None)
    pesos = partes.pesos(partes.achatar(suite), {"modulos": suite.medidos})
    donos = partes.dividir(pesos, total)
    meus = [grupo for grupo in suite if donos[grupo.nome] == indice]
    selecionados = partes.Parte(meus, suite.medidos)
    esperados = sorted(t.id() for t in partes.achatar(selecionados))
    resultado = unittest.TextTestRunner(verbosity=2, resultclass=Registro).run(selecionados)
    if not resultado.wasSuccessful():
        return 1
    if sorted(resultado.ids) != esperados:
        raise ValueError("Os testes executados não coincidem com os selecionados")
    registro = {"ids": resultado.ids, "pulos": [t.id() for t, _ in resultado.skipped]}
    destino.write_text(json.dumps(registro), encoding="utf-8")
    return 0


def processo(raiz, indice, total):
    pasta = raiz / str(indice)
    pasta.mkdir()
    destino = pasta / "registro.json"
    ambiente = dict(os.environ, HOME=str(pasta), TMPDIR=str(pasta))
    comando = [sys.executable, "-u", "-m", "scripts.freios.nucleos", str(indice), str(total), str(destino)]
    feito = subprocess.run(comando, env=ambiente, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
    sys.stderr.buffer.write(feito.stdout)
    if feito.returncode or not destino.exists():
        print(f"Processo {indice} não terminou os testes (código {feito.returncode})", file=sys.stderr)
        return None
    return json.loads(destino.read_text(encoding="utf-8"))


def rodar(total, destino):
    with tempfile.TemporaryDirectory() as pasta, ThreadPoolExecutor(max_workers=total) as fila:
        registros = list(fila.map(lambda i: processo(Path(pasta), i, total), range(total)))
    if None in registros:
        return 1
    saida = {chave: sorted(item for r in registros for item in r[chave]) for chave in ("ids", "pulos")}
    destino.write_text(json.dumps(saida, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    if len(sys.argv) == 4:
        sys.exit(executar(int(sys.argv[1]), int(sys.argv[2]), Path(sys.argv[3])))
    sys.exit(rodar(int(sys.argv[1]), Path(sys.argv[2])))
