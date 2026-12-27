import math
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from scripts.mutar import diff, js_stryker, ligados, ordem, processos, python_cosmic, relatorio
from scripts.mutar.pedido import Pedido, avisar_na_hora

EQUIVALENTES = "scripts/mutar/equivalentes.json"
ORDEM = str(Path(__file__).with_name("ordem.py"))
DEPENDENCIAS_DE_FORA = ("scripts/freios/node_modules", "scripts/mutar/node_modules")
PRAZO_SEM_MUTANTE_S = 900
PRAZO_S = 24 * 60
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


def comando_em_ordem(arquivo, testes):
    de_python = [t for t in testes if t.endswith(".py")]
    partes = [shlex.join([sys.executable, "-B", ORDEM, arquivo, *de_python])] if de_python else []
    de_js = [t for t in testes if not t.endswith(".py")]
    return " && ".join(partes + ([comando_dos_testes(de_js)] if de_js else []))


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


def nucleos():
    afinidade = getattr(os, "sched_getaffinity", None)
    return len(afinidade(0)) if afinidade else os.cpu_count() or 1


def sem_mutantes(copias, comando, fim=math.inf):
    fim = min(fim, time.monotonic() + PRAZO_SEM_MUTANTE_S)
    feitos = processos.rodar([(["sh", "-c", comando], copia) for copia in copias], fim)
    ruim = next((f for f in feitos if f.codigo != 0), None)
    return max(f.gasto for f in feitos), ruim


def sem_mutante(copia, comando):
    gasto, ruim = sem_mutantes([copia], comando)
    if not ruim:
        return 0, gasto, ""
    return 1 if ruim.codigo is None else ruim.codigo, gasto, _fim_da_falha(ruim)


def _fim_da_falha(feito):
    linhas = feito.saida.splitlines()
    nomes = [linha for linha in linhas if linha.startswith(("ERROR: ", "FAIL: "))]
    aviso = [f"passou de {feito.gasto:.0f} s"] if feito.codigo is None else []
    return "\n".join(aviso + nomes + linhas[-LINHAS_DA_FALHA:])


def motor(pedido):
    if Path(pedido.arquivo).suffix in diff.PYTHON:
        return python_cosmic.mutar(pedido)
    return js_stryker.mutar(pedido)


@dataclass(frozen=True)
class Rodada:
    raiz: Path
    copias: tuple
    mutar: object
    fim: float
    avisar: object
    fatia: tuple = (0, 1)


def _coletar(rodada, item, linhas, dados):
    rodada.avisar(f"andamento: {item['arquivo']}: cobertura por teste")
    comando = f"export {ordem.COLETAR}=1; {comando_em_ordem(item['arquivo'], item['testes'])}"
    gasto, _ = sem_mutantes(rodada.copias[:1], comando, rodada.fim)
    mapa = ordem.ler_mapa(os.environ[ordem.PASTA], item["arquivo"])
    inteiras = sorted(n for n in linhas if ordem.selecionar(mapa, Path(rodada.copias[0], item["arquivo"]), [n]) is None)
    if inteiras:
        onde = ", ".join(f"{a}" if a == b else f"{a}-{b}" for a, b in diff.intervalos(inteiras))
        dados["avisos"].append(
            f"{item['arquivo']}, linhas {onde}: rodou o arquivo de teste todo (a cobertura não viu teste nelas ou elas rodam fora de um teste)"
        )
    return gasto


def _medir_com_a_carga_dos_mutantes(rodada, item, comando, dados):
    copias = rodada.copias if Path(item["arquivo"]).suffix in diff.PYTHON else rodada.copias[:1]
    rodada.avisar(f"andamento: {item['arquivo']}: testes sem mutante em {len(copias)} cópias juntas")
    gasto, ruim = sem_mutantes(copias, comando, rodada.fim)
    if ruim and len(copias) > 1 and time.monotonic() < rodada.fim:
        juntos, copias = _fim_da_falha(ruim), copias[:1]
        gasto, ruim = sem_mutantes(copias, comando, rodada.fim)
        if not ruim:
            dados["avisos"].append(f"{item['arquivo']} rodou com 1 processo: os testes falham quando juntos:\n{juntos}")
    if ruim and time.monotonic() < rodada.fim:
        dados["problemas"].append(f"os testes de {item['arquivo']} falham sem mutante:\n{_fim_da_falha(ruim)}")
        return None
    return gasto, copias


def _um_arquivo(rodada, item, linhas, dados):
    comando = comando_em_ordem(item["arquivo"], item["testes"])
    copias, gasto, inteiro = rodada.copias, 0, 0
    if time.monotonic() < rodada.fim:
        if Path(item["arquivo"]).suffix in diff.PYTHON:
            inteiro = _coletar(rodada, item, linhas, dados)
        pelas_linhas = f"export {ordem.LINHAS}={','.join(map(str, sorted(linhas)))}; {comando}"
        medido = _medir_com_a_carga_dos_mutantes(rodada, item, pelas_linhas, dados)
        if not medido:
            return
        gasto, copias = medido
    limite_s = max(30, round(max(gasto, inteiro) * 3) + 10)
    pedido = Pedido(
        rodada.raiz,
        copias[0],
        item["arquivo"],
        linhas,
        comando,
        limite_s,
        copias=copias,
        fim=rodada.fim,
        avisar=rodada.avisar,
        problemas=dados["problemas"],
        fatia=rodada.fatia,
    )
    try:
        total, mutantes = rodada.mutar(pedido)
    except (OSError, subprocess.CalledProcessError) as erro:
        dados["problemas"].append(f"a ferramenta falhou em {item['arquivo']}: {erro}")
        return
    item.update(no_arquivo=total, nas_linhas=len(mutantes))
    dados["mutantes"] += mutantes


def _o_que_faltou(dados, prazo_s):
    faltam = Counter(m["arquivo"] for m in dados["mutantes"] if m["estado"] == "nao_rodado")
    if not faltam:
        return []
    onde = ", ".join(f"{arquivo} ({quantos})" for arquivo, quantos in sorted(faltam.items()))
    return [f"PARCIAL: prazo interno de {prazo_s} s estourado, faltaram {faltam.total()} mutantes: {onde}"]


@dataclass(frozen=True)
class Limites:
    prazo_s: int = PRAZO_S
    processos: int | None = None
    avisar: object = avisar_na_hora
    fatia: tuple = (0, 1)


def aceitar_equivalentes(raiz, dados, codigo):
    fontes = {a: Path(raiz, a).read_text(encoding="utf-8", errors="replace").split("\n") for a in codigo}
    equivalentes, _ = relatorio.ler_equivalentes(Path(raiz, EQUIVALENTES))
    dados["avisos"] += relatorio.aceitar(dados["mutantes"], equivalentes, fontes, codigo)


def rodar(raiz, base, mutar=motor, limites=Limites()):
    inicio = time.monotonic()
    fim = inicio + limites.prazo_s
    dados, codigo = planejar(raiz, base)
    if codigo and not dados["problemas"]:
        com_python = any(Path(a).suffix in diff.PYTHON for a in codigo)
        with tempfile.TemporaryDirectory(prefix="mutar-") as pasta:
            copias = tuple(
                Path(pasta, f"copia-{n}") for n in range((limites.processos or nucleos()) if com_python else 1)
            )
            for copia in copias:
                copiar(raiz, copia)
            os.environ[ordem.PASTA] = pasta
            rodada = Rodada(raiz, copias, mutar, fim, limites.avisar, limites.fatia)
            desta = [i for i in dados["arquivos"] if not limites.fatia[0] or Path(i["arquivo"]).suffix in diff.PYTHON]
            for item in desta:
                _um_arquivo(rodada, item, codigo[item["arquivo"]], dados)
        if time.monotonic() >= fim:
            dados["problemas"] += _o_que_faltou(dados, limites.prazo_s)
        if limites.fatia[1] == 1:
            aceitar_equivalentes(raiz, dados, codigo)
    dados["segundos"] = time.monotonic() - inicio
    return dados
