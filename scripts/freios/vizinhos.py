import re
import subprocess
import sys
import time
from pathlib import PurePosixPath

from scripts.freios.contexto import carregar_json
from scripts.freios.git import git, ponto_de_comparacao
from scripts.freios.testes import ambiente_sem_git

SEGUNDOS_PREVISTOS = 10
SEGUNDOS_NO_MAXIMO = 20
SEM_MEDIDA = 0.3
DE_FORA = re.compile(r"No module named '(\w+)")
LINHAS_DA_SAIDA = 40
IMPORTA = re.compile(r"^(?:\s*(?:from|import)\s.*|    \w+,)$", re.M)


def _importados(texto):
    return set(re.findall(r"\w+", " ".join(IMPORTA.findall(texto))))


def _mudados(raiz, ponto):
    saida = git(raiz, "diff", "--name-only", "--diff-filter=ACMR", "-z", ponto, "HEAD", "--", "*.py")
    return [PurePosixPath(nome) for nome in saida.decode("utf-8").split("\0") if nome]


def escolher(raiz, mudados):
    achados = {c for c in mudados if c.name.startswith("test_")}
    for pasta in {c.parent for c in mudados}:
        nomes = {c.stem for c in mudados if c.parent == pasta}
        for teste in (raiz / pasta).glob("test_*.py"):
            if teste.stem[5:] in nomes or nomes & _importados(teste.read_text(encoding="utf-8", errors="replace")):
                achados.add(pasta / teste.name)
    return sorted(".".join(c.with_suffix("").parts) for c in achados)


def caber(modulos, tempos):
    cabem, total = [], 0
    for nome in sorted(modulos, key=lambda n: (tempos.get(n, SEM_MEDIDA), n)):
        total += tempos.get(nome, SEM_MEDIDA)
        if total > SEGUNDOS_PREVISTOS:
            break
        cabem.append(nome)
    return cabem


def envia_o_head(raiz, entrada):
    enviados = {partes[1] for partes in map(str.split, entrada.splitlines()) if len(partes) == 4}
    return git(raiz, "rev-parse", "HEAD").decode("utf-8").strip() in enviados


def _rodar(raiz, modulos):
    inicio = time.monotonic()
    try:
        resposta = subprocess.run(
            [sys.executable, "-m", "unittest", "-f", *modulos],
            cwd=raiz,
            env=ambiente_sem_git(),
            capture_output=True,
            check=False,
            timeout=SEGUNDOS_NO_MAXIMO,
        )
    except subprocess.TimeoutExpired:
        return 0, [f"aviso: os testes vizinhos passaram de {SEGUNDOS_NO_MAXIMO} s e parei; quem confere é o CI"]
    if resposta.returncode == 0:
        return 0, [f"✓ testes vizinhos: {len(modulos)} módulo(s) em {time.monotonic() - inicio:.1f} s"]
    texto = resposta.stderr.decode("utf-8", errors="replace")
    falta = DE_FORA.search(texto)
    if falta and not (raiz / falta[1]).exists():
        return 0, [f"aviso: parei os testes vizinhos, falta o pacote {falta[1]} aqui; quem confere é o CI"]
    saida = texto.strip().splitlines()[-LINHAS_DA_SAIDA:]
    return 1, ["✗ testes vizinhos do que a branch mudou", *saida, f"  Conserto: python -m unittest {' '.join(modulos)}"]


def conferir(raiz, base):
    ponto = ponto_de_comparacao(raiz, base)
    if ponto is None:
        return 0, []
    modulos = escolher(raiz, _mudados(raiz, ponto))
    cabem = caber(modulos, carregar_json("tempos.json")["modulos"])
    codigo, linhas = _rodar(raiz, cabem) if cabem else (0, [])
    fora = len(modulos) - len(cabem)
    if fora:
        linhas.append(f"aviso: {fora} módulo(s) de teste vizinho não cabem em {SEGUNDOS_PREVISTOS} s e ficam para o CI")
    return codigo, linhas
