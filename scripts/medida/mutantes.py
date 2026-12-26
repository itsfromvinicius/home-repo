import json
import os
import re
import subprocess
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

LINHA = re.compile(r"\s*scripts\.freios\.(\w+)\.(\S+): (.+)")
FORA = {"apoio_de_teste", "instalar"}


def modulos():
    pasta = Path("scripts/freios")
    nomes = [p for p in pasta.glob("*.py") if not p.name.startswith(("test_", "__")) and p.stem not in FORA]
    return [p.stem for p in sorted(nomes, key=lambda p: (-p.stat().st_size, p.name))]


def da_parte(qual, quantas):
    return modulos()[qual - 1::quantas]


def ler(texto):
    contas, vivos = defaultdict(Counter), []
    for linha in texto.splitlines():
        achado = LINHA.match(linha)
        if achado:
            contas[achado[1]][achado[3].strip()] += 1
            if achado[3].strip() != "killed":
                vivos.append(linha.strip())
    return contas, vivos


def problemas(meus, contas):
    ruins = []
    for nome in meus:
        conta = contas.get(nome, Counter())
        if conta["not checked"]:
            ruins.append(f"{nome}: {conta['not checked']} mutantes sem testar")
    if not sum(contas[n]["killed"] + contas[n]["survived"] for n in meus if n in contas):
        ruins.append("nenhum mutante foi testado (killed + survived = 0)")
    return ruins


def rodar(qual, quantas, saida):
    meus = da_parte(qual, quantas)
    inicio = time.time()
    feito = subprocess.run(["mutmut", "run", *(f"scripts.freios.{n}.*" for n in meus)], capture_output=True, text=True, errors="replace", check=False)
    gasto = time.time() - inicio
    texto = (feito.stdout + feito.stderr).replace("\r", "\n")
    linhas = [x for x in texto.splitlines() if not re.match(r". (\d+/|Running|Generating|Listing)", x)]
    print("\n".join(linhas[-70:]))
    lista = subprocess.run(["mutmut", "results", "--all", "true"], capture_output=True, text=True, check=False).stdout
    contas, vivos = ler(lista)
    contas = {n: contas[n] for n in meus if n in contas}
    vivos = [v for v in vivos if v.split(".")[2] in meus]
    Path(saida).write_text(json.dumps(dict(segundos=round(gasto, 1), contas=contas, vivos=vivos), ensure_ascii=False, indent=1), encoding="utf-8")
    ruins = problemas(meus, contas)
    print(f"parte {qual}/{quantas}: {gasto:.0f} s; mutmut saiu com {feito.returncode}")
    for nome in contas:
        print(nome, dict(contas[nome]))
    print("\n".join("REPROVADO: " + r for r in ruins))
    return 1 if ruins or feito.returncode else 0


if __name__ == "__main__":
    sys.exit(rodar(*map(int, os.environ["PARTE"].split("/")), sys.argv[1]))
