import sys
import types
import unittest
from pathlib import Path


class Medicao(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.acertos = 0
        self.assercao = False

    def addSuccess(self, test):
        super().addSuccess(test)
        self.acertos += 1

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.assercao = issubclass(err[0], AssertionError)


def medir():
    sys.path.insert(0, str(Path.cwd()))
    modulo = types.ModuleType("caso_do_revisor")
    sys.modules[modulo.__name__] = modulo
    exec(compile(sys.stdin.read(), "caso_do_revisor.py", "exec"), vars(modulo))
    suite = unittest.defaultTestLoader.loadTestsFromModule(modulo)
    resultado = Medicao()
    suite.run(resultado)
    if resultado.testsRun != 1 or resultado.skipped or resultado.errors or resultado.expectedFailures:
        return 2
    if resultado.wasSuccessful() and resultado.acertos == 1:
        return 10
    if resultado.assercao and len(resultado.failures) == 1 and not resultado.unexpectedSuccesses:
        return 11
    return 2


if __name__ == "__main__":
    try:
        estado = medir()
    except SystemExit:
        estado = 2
    sys.exit(estado)
