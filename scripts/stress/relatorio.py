import sys
import time
import unittest


def veredito(rodados, quebrados, pulados):
    if quebrados:
        return "FALHOU"
    return "FALTA PROVA" if pulados or not rodados else "PASSOU"


def motivo(rastro):
    linhas = [linha for linha in rastro.strip().splitlines() if linha.strip()]
    erros = [linha for linha in linhas if "Error" in linha and not linha.startswith(" ")]
    return (erros or linhas)[-1][:300]


class Suite(unittest.TestSuite):
    def run(self, result, debug=False):
        casos = list(self)
        comeco = time.monotonic()
        super().run(result, debug)
        sys.stdout.write("\n".join(resumo(casos, result, time.monotonic() - comeco)) + "\n")
        return result


def resumo(casos, resultado, segundos):
    quebrados = {caso.id(): rastro for caso, rastro in resultado.failures + resultado.errors}
    pulados = {caso.id(): razao for caso, razao in resultado.skipped}
    linhas = [""]
    for caso in casos:
        if caso.id() in quebrados:
            linhas.append(f"falhou {caso.id()} passo: {caso.agora}: {motivo(quebrados[caso.id()])}")
        elif caso.id() in pulados:
            linhas.append(f"pulado {caso.id()} falta de prova: {pulados[caso.id()]}")
        else:
            linhas.append(f"passou {caso.id()}")
    linhas.append(veredito(resultado.testsRun, len(quebrados), len(pulados)))
    linhas.append(f"Tempo: {segundos:.0f} s")
    return linhas
