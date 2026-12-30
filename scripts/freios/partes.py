import json
import os
import re
import sys
import time
import unittest
from collections import defaultdict
from itertools import groupby
from pathlib import Path

from scripts.freios.contexto import carregar_json

SEGUNDOS_POR_TESTE = 0.01
CORTE = 0.5
MARCA = "tempo-de-modulo"
MEDIDO = re.compile(rf"{MARCA} (\S+) (\d+\.\d+)")
TEMPOS = Path(__file__).with_name("tempos.json")


class Cronometrada(unittest.TestSuite):
    def __init__(self, nome, testes):
        super().__init__(testes)
        self.nome = nome

    def run(self, result, debug=False):
        inicio = time.monotonic()
        pulados = len(result.skipped)
        super().run(result, debug)
        if self.nome.startswith("scripts.video.") and os.environ.get("EXIGIR_FFMPEG") == "1":
            reprovar_pulos(result, pulados)
        sys.stderr.write(f"\n{MARCA} {self.nome} {time.monotonic() - inicio:.2f}\n")
        return result


def reprovar_pulos(resultado, inicio):
    for teste, motivo in resultado.skipped[inicio:]:
        if re.search("ffmpeg|ffprobe", motivo, re.I):
            try:
                raise AssertionError(f"Teste de vídeo pulado: {motivo}")
            except AssertionError:
                resultado.addFailure(teste, sys.exc_info())


def regravar(registro, medidas):
    medidos = {nome: float(segundos) for nome, segundos in MEDIDO.findall(registro)}
    if not medidos:
        raise ValueError(f"nenhuma linha '{MARCA}' no registro: passe o de uma rodada dos testes do CI")
    juntos = medidas["modulos"] | medidos
    return medidas | {"modulos": {nome: juntos[nome] for nome in sorted(juntos) if juntos[nome] >= CORTE}}


def achatar(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from achatar(item)
        else:
            yield item


def modulo(teste):
    return type(teste).__module__


def pesos(testes, medidas):
    por_modulo = defaultdict(float)
    for teste in testes:
        por_modulo[modulo(teste)] += SEGUNDOS_POR_TESTE
    return {
        nome: medidas["modulos"][nome] if nome in medidas["modulos"] else estimado
        for nome, estimado in por_modulo.items()
    }


def dividir(por_modulo, quantas):
    cargas, donos = [0.0] * quantas, {}
    for nome in sorted(por_modulo, key=lambda n: (-por_modulo[n], n)):
        menor = cargas.index(min(cargas))
        donos[nome] = menor
        cargas[menor] += por_modulo[nome]
    return donos


def da_parte(testes, medidas, qual, quantas):
    donos = dividir(pesos(testes, medidas), quantas)
    return [teste for teste in testes if donos[modulo(teste)] == qual - 1]


def pedida(texto):
    achado = re.fullmatch(r"([1-9]\d*)/([1-9]\d*)", texto)
    if not achado or int(achado[1]) > int(achado[2]):
        raise ValueError(
            f"PARTE={texto!r}: use qual/quantas, por exemplo PARTE=2/4 python -m unittest scripts.freios.partes"
        )
    return int(achado[1]), int(achado[2])


def load_tests(_carregador, _testes, _padrao):
    qual, quantas = pedida(os.environ.get("PARTE", ""))
    carregador = unittest.TestLoader()
    testes = list(achatar(carregador.discover(".")))
    if carregador.errors:
        raise ImportError(
            f"{len(carregador.errors)} módulo(s) de teste não carregaram, então a divisão não vale:\n"
            + "\n".join(carregador.errors)
        )
    if os.environ.get("ROBO_EM_JOB_PROPRIO") == "1":
        testes = [teste for teste in testes if not modulo(teste).startswith("scripts.robo_facebook.")]
    meus = da_parte(testes, carregar_json("tempos.json"), qual, quantas)
    if not meus:
        raise ValueError(f"a parte {qual} de {quantas} ficou sem nenhum teste")
    sys.stderr.write(f"parte {qual} de {quantas}: {len(meus)} dos {len(testes)} testes\n")
    return unittest.TestSuite(Cronometrada(nome, grupo) for nome, grupo in groupby(meus, modulo))


if __name__ == "__main__":
    novas = regravar(sys.stdin.read(), carregar_json("tempos.json"))
    TEMPOS.write_text(json.dumps(novas, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
