import json
import sys
import traceback
import types
import unittest
from pathlib import Path


class Medicao(unittest.TestResult):
    def __init__(self, metodo):
        super().__init__()
        self.codigo = metodo.__code__
        self.acertos = 0
        self.assercoes = 0

    def addSuccess(self, test):
        super().addSuccess(test)
        self.acertos += 1

    def contar(self, erro):
        if erro and issubclass(erro[0], AssertionError):
            if any(frame.f_code is self.codigo for frame, _ in traceback.walk_tb(erro[2])):
                self.assercoes += 1

    def addFailure(self, test, err):
        self.contar(err)
        super().addFailure(test, err)

    def addSubTest(self, test, subtest, err):
        self.contar(err)
        super().addSubTest(test, subtest, err)

    def estado(self):
        if self.testsRun != 1 or self.skipped or self.errors or self.expectedFailures or self.unexpectedSuccesses:
            return 2
        if self.wasSuccessful() and self.acertos == 1:
            return 10
        return 11 if self.assercoes and self.assercoes == len(self.failures) else 2


def do_repositorio(nome):
    casos = list(unittest.defaultTestLoader.loadTestsFromName(nome))
    return casos[0] if len(casos) == 1 and isinstance(casos[0], unittest.TestCase) else None


def do_texto():
    modulo = types.ModuleType("caso_do_revisor")
    sys.modules[modulo.__name__] = modulo
    exec(compile(sys.stdin.read(), "caso_do_revisor.py", "exec"), vars(modulo))
    classes = [
        c
        for c in vars(modulo).values()
        if isinstance(c, type) and c.__module__ == modulo.__name__ and issubclass(c, unittest.TestCase)
    ]
    if len(classes) != 1:
        return None
    classe = classes[0]
    nomes = unittest.defaultTestLoader.getTestCaseNames(classe)
    if len(nomes) != 1 or nomes[0] not in vars(classe):
        return None
    return classe(nomes[0])


def medir():
    sys.path.insert(0, str(Path.cwd()))
    caso = do_repositorio(sys.argv[2]) if len(sys.argv) > 2 else do_texto()
    metodo = getattr(caso, getattr(caso, "_testMethodName", ""), None)
    if not hasattr(metodo, "__code__"):
        return 2
    resultado = Medicao(metodo)
    unittest.TestSuite([caso]).run(resultado)
    for _, rastro in resultado.failures + resultado.errors:
        print(rastro, file=sys.stderr)
    estado = resultado.estado()
    Path(sys.argv[1]).write_text(json.dumps([type(caso).__qualname__, caso._testMethodName, estado]), encoding="utf-8")
    return estado


if __name__ == "__main__":
    try:
        estado = medir()
    except SystemExit:
        estado = 2
    sys.exit(estado)
