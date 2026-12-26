import sys
certa = sys.stdin.read() == "EAA" + "L" * 60
print("ENSAIO: não parece uma chave" if certa else "ENSAIO: chave trocada")
sys.exit(1 if certa else 9)
