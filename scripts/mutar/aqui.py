import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from scripts.mutar import diff, js_stryker, ligados, python_cosmic, relatorio
from scripts.mutar.pedido import Pedido

EQUIVALENTES = "scripts/mutar/equivalentes.json"
DEPENDENCIAS_DE_FORA = ("scripts/freios/node_modules", "scripts/mutar/node_modules")
PRAZO_SEM_MUTANTE_S = 900
LINHAS_DA_FALHA = 30


def planejar(raiz, base):
    base = diff.base_comum(raiz, base)
    mudadas = diff.linhas_mudadas(raiz, base)
    codigo = {a: n for a, n in mudadas.items() if Path(a).suffix in diff.PYTHON | diff.JS and not diff.eh_teste(a)}
    nao_conferidos = sorted(a for a in mudadas if Path(a).suffix in diff.SEM_COBERTURA and not diff.eh_teste(a))
    testes = ligados.testes_ligados(raiz, sorted(codigo)) if codigo else {}
    for arquivo in codigo:
        if Path(arquivo).suffix in diff.PYTHON:
            testes[arquivo] = [t for t in testes[arquivo] if t.endswith(".py")]
    dados = {"base": base, "arquivos": [], "mutantes": [], "segundos": 0, "problemas": [], "avisos": []}
    dados["nao_conferidos"] = nao_conferidos
    for arquivo in sorted(codigo):
        item = {"arquivo": arquivo, "linhas": diff.intervalos(codigo[arquivo]), "testes": testes[arquivo]}
        dados["arquivos"].append(item | {"no_arquivo": None, "nas_linhas": 0})
        if not testes[arquivo]:
            dados["problemas"].append(f"nenhum teste importa o código mudado em {arquivo}")
    _, ruins = relatorio.ler_equivalentes(Path(raiz, EQUIVALENTES))
    dados["problemas"] += ruins
    return dados, codigo


def comando_dos_testes(testes, python=None):
    partes = []
    de_python = [t for t in testes if t.endswith(".py")]
    de_js = [t for t in testes if not t.endswith(".py")]
    if de_python:
        partes.append(shlex.join([python or sys.executable, "-B", "-m", "unittest", "-f", *de_python]))
    if de_js:
        partes.append(shlex.join(["node", "--test", *de_js]))
    return " && ".join(partes)


def copiar(raiz, destino):
    for caminho in sorted(ligados.arquivos_do_repositorio(raiz)):
        alvo = Path(destino, caminho)
        alvo.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(Path(raiz, caminho), alvo, follow_symlinks=False)
    quem = ("-c", "user.name=mutar", "-c", "user.email=mutar@localhost", "-c", "core.hooksPath=/dev/null")
    diff.git(destino, "init", "-q")
    diff.git(destino, "add", "-A", "-f")
    diff.git(destino, *quem, "commit", "-q", "-m", "copia")
    for pasta in DEPENDENCIAS_DE_FORA:
        if Path(raiz, pasta).is_dir():
            Path(destino, pasta).parent.mkdir(parents=True, exist_ok=True)
            Path(destino, pasta).symlink_to(Path(raiz, pasta).resolve())


def sem_mutante(copia, comando):
    ambiente = os.environ | {"PYTHONDONTWRITEBYTECODE": "1"}
    inicio = time.monotonic()
    feito = subprocess.run(
        comando, shell=True, cwd=copia, env=ambiente, capture_output=True, text=True, errors="replace",
        check=False, timeout=PRAZO_SEM_MUTANTE_S,
    )
    fim = "\n".join((feito.stdout + feito.stderr).splitlines()[-LINHAS_DA_FALHA:])
    return feito.returncode, time.monotonic() - inicio, fim


def motor(pedido):
    if Path(pedido.arquivo).suffix in diff.PYTHON:
        return python_cosmic.mutar(pedido)
    return js_stryker.mutar(pedido)


def _um_arquivo(onde, item, linhas, dados):
    raiz, copia, mutar = onde
    comando = comando_dos_testes(item["testes"])
    codigo, gasto, fim = sem_mutante(copia, comando)
    if codigo:
        dados["problemas"].append(f"os testes de {item['arquivo']} falham sem mutante:\n{fim}")
        return
    limite_s = max(30, round(gasto * 3) + 10)
    try:
        total, mutantes = mutar(Pedido(raiz, copia, item["arquivo"], linhas, comando, limite_s))
    except (OSError, subprocess.CalledProcessError) as erro:
        dados["problemas"].append(f"a ferramenta falhou em {item['arquivo']}: {erro}")
        return
    item.update(no_arquivo=total, nas_linhas=len(mutantes))
    dados["mutantes"] += mutantes


def rodar(raiz, base, mutar=motor):
    inicio = time.monotonic()
    dados, codigo = planejar(raiz, base)
    if codigo and not dados["problemas"]:
        with tempfile.TemporaryDirectory(prefix="mutar-") as pasta:
            copia = Path(pasta, "copia")
            copiar(raiz, copia)
            for item in dados["arquivos"]:
                _um_arquivo((raiz, copia, mutar), item, codigo[item["arquivo"]], dados)
        fontes = {a: Path(raiz, a).read_text(encoding="utf-8", errors="replace").split("\n") for a in codigo}
        equivalentes, _ = relatorio.ler_equivalentes(Path(raiz, EQUIVALENTES))
        dados["avisos"] += relatorio.aceitar(dados["mutantes"], equivalentes, fontes, codigo)
    dados["segundos"] = time.monotonic() - inicio
    return dados
