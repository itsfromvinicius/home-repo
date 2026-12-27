import sys
from pathlib import Path

if __name__ == "__main__":
    certa = sys.stdin.read() == "EAA" + "L" * 60 and sys.argv[1:] == ["--instagram"]
    vez = Path(__file__).with_name("vez")
    if certa and vez.exists():
        print("deu certo")
        sys.exit(0)
    vez.touch()
    print("ENSAIO: não parece uma chave" if certa else "ENSAIO: chave trocada")
    sys.exit(1 if certa else 9)
