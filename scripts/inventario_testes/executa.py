import contextlib
import io
import json
import sys
import unittest


def _ids(pares):
    return sorted({getattr(teste, "test_case", teste).id() for teste, _ in pares})


def rodar(modulos):
    suite = unittest.defaultTestLoader.loadTestsFromNames(modulos)
    rodados = []

    class Anota(unittest.TextTestResult):
        def startTest(self, test):
            rodados.append(test.id())
            super().startTest(test)

    saida = io.StringIO()
    with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(saida):
        resultado = unittest.TextTestRunner(stream=saida, resultclass=Anota).run(suite)
    inesperados = {teste.id() for teste in resultado.unexpectedSuccesses}
    return dict(
        rodados=sorted(rodados),
        pulados=_ids(resultado.skipped),
        falhas=sorted(set(_ids(resultado.failures + resultado.errors)) | inesperados),
    )


if __name__ == "__main__":
    destino, *modulos = sys.argv[1:]
    with open(destino, "w", encoding="utf-8") as arquivo:
        json.dump(rodar(modulos), arquivo)
