import io
import subprocess
import sys
import tarfile
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from scripts.prova_dos_checks import agregado, referencia
from scripts.prova_dos_checks.formato import Inconclusivo
from scripts.prova_dos_checks.mutantes import MUTANTES

TESTE_TEXTUAL = "scripts.freios.test_workflows"
PRAZO_S = 120


@dataclass(frozen=True)
class Linha:
    nome: str
    legitimo: bool
    textual_passou: bool
    parecer: agregado.Parecer

    @property
    def controle_acertou(self):
        return self.parecer.veredito == (agregado.ACEITO if self.legitimo else agregado.REGRESSAO)


@dataclass(frozen=True)
class Comparacao:
    linhas: tuple
    textual_s: float
    controle_s: float


def _textual(copia):
    try:
        resposta = subprocess.run(
            [sys.executable, "-m", "unittest", TESTE_TEXTUAL],
            cwd=copia,
            capture_output=True,
            timeout=PRAZO_S,
            check=False,
        )
    except subprocess.TimeoutExpired as erro:
        raise Inconclusivo("o teste textual passou do prazo") from erro
    return resposta.returncode == 0


def _cronometrar(funcao, *args):
    inicio = time.perf_counter()
    saida = funcao(*args)
    return saida, time.perf_counter() - inicio


def comparar(raiz, commit, mutantes=MUTANTES):
    original = referencia.ler(raiz, commit, agregado.WORKFLOW)
    plantados = [(mutante, mutante.plantar(original)) for mutante in mutantes]
    ausentes = [mutante.nome for mutante, texto in plantados if texto is None]
    if ausentes:
        raise Inconclusivo(f"mutantes que não couberam neste workflow: {', '.join(ausentes)}")
    with tempfile.TemporaryDirectory() as copia:
        with tarfile.open(fileobj=io.BytesIO(referencia.git(raiz, "archive", commit))) as pacote:
            pacote.extractall(copia, filter="data")
        arquivo = Path(copia) / agregado.WORKFLOW
        if not _textual(copia):
            raise Inconclusivo("o teste textual já falha na cópia sem mutante")
        linhas, textual_s, controle_s = [], 0.0, 0.0
        for mutante, texto in plantados:
            arquivo.write_text(texto, encoding="utf-8", newline="\n")
            passou, gasto_textual = _cronometrar(_textual, copia)
            parecer, gasto_controle = _cronometrar(agregado.julgar, texto)
            textual_s, controle_s = textual_s + gasto_textual, controle_s + gasto_controle
            linhas.append(Linha(mutante.nome, mutante.legitimo, passou, parecer))
    return Comparacao(tuple(linhas), textual_s / len(linhas), controle_s / len(linhas))
