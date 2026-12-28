import sys
import unittest


def reprovacoes(resultado):
    if not resultado.testsRun and not resultado.skipped:
        return ["nenhum teste encontrado"]
    pulados = [f"teste pulado: {teste.id()}: {motivo}" for teste, motivo in resultado.skipped]
    if resultado.wasSuccessful():
        return pulados
    return ["há teste que falhou", *pulados]


def rodar(pastas, raiz=".", saida=None):
    saida = saida or sys.stderr
    motivos = []
    for pasta in pastas:
        testes = unittest.TestLoader().discover(pasta, top_level_dir=raiz)
        resultado = unittest.TextTestRunner(stream=saida, verbosity=2).run(testes)
        motivos += [f"{pasta}: {motivo}" for motivo in reprovacoes(resultado)]
    for motivo in motivos:
        saida.write(f"REPROVADO {motivo}\n")
    return 1 if motivos else 0


def main(argumentos):
    if not argumentos:
        sys.stderr.write("uso: python -m scripts.testes_sem_pulo <pasta de testes>...\n")
        return 2
    return rodar(argumentos)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
