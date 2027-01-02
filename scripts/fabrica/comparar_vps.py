import re
import sys
from collections import defaultdict
from pathlib import Path

PASSO = re.compile(r"\bpasso #(\d+) ([0-9a-f]{40}) (\S+)$")
MINIMO = 20


def propostas(linhas):
    casos = defaultdict(set)
    for linha in linhas:
        if registro := PASSO.search(linha.rstrip()):
            numero, sha, proposta = registro.groups()
            casos[numero, sha].add(proposta)
    return casos


def comparar(actions, vps):
    pares = actions.keys() & vps.keys()
    diferentes = []
    for chave in sorted(pares):
        if actions[chave] != vps[chave] or len(actions[chave]) != 1:
            diferentes.append(chave)
    return len(pares), diferentes


def main(caminhos):
    actions, vps = (propostas(Path(nome).read_text().splitlines()) for nome in caminhos)
    pares, diferentes = comparar(actions, vps)
    for chave in diferentes:
        print(*chave, "Actions:", sorted(actions[chave]), "VPS:", sorted(vps[chave]))
    print(f"{pares} pares PR/ponta; {len(diferentes)} divergências ou mudanças de proposta")
    print(f"Sem par: Actions {len(actions) - pares}, VPS {len(vps) - pares}")
    return int(pares < MINIMO or bool(diferentes))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
