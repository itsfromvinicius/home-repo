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
LIMITE_SEM_MEDIDA = 10
MARCA = "tempo-de-modulo"
MEDIDO = re.compile(rf"{MARCA} (\S+) (\d+\.\d+)")
TEMPOS = Path(__file__).with_name("tempos.json")


class Parte(unittest.TestSuite):
    def __init__(self, modulos, medidos):
        super().__init__(modulos)
        self.modulos = modulos
        self.medidos = medidos

    def run(self, result, debug=False):
        super().run(result, debug)
        aviso = aviso_de_medida({m.nome: m.segundos for m in self.modulos}, self.medidos)
        if aviso:
            sys.stderr.write(f"\n{aviso}\n")
        return result


def aviso_de_medida(duracoes, medidos):
    faltam = [segundos for nome, segundos in duracoes.items() if nome not in medidos and segundos >= CORTE]
    if sum(faltam) <= LIMITE_SEM_MEDIDA:
        return None
    return (
        f"::warning title=Tempos dos testes velhos::nesta parte, {len(faltam)} módulo(s) sem medida somam "
        f"{sum(faltam):.1f} s (limite {LIMITE_SEM_MEDIDA} s). Conserto: gh run view <rodada verde de Freios na main> "
        "--log | python -m scripts.freios.partes"
    )


class Cronometrada(unittest.TestSuite):
    def __init__(self, nome, testes):
        super().__init__(testes)
        self.nome = nome
        self.segundos = 0.0

    def run(self, result, debug=False):
        inicio = time.monotonic()
        pulados = len(result.skipped)
        super().run(result, debug)
        if self.nome.startswith("scripts.video.") and os.environ.get("EXIGIR_FFMPEG") == "1":
            reprovar_pulos(result, pulados)
        self.segundos = time.monotonic() - inicio
        sys.stderr.write(f"\n{MARCA} {self.nome} {self.segundos:.2f}\n")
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


SOZINHOS = {
    "scripts.video.revisar.test_isolamento": "limpa o ambiente e compara HOME com a pasta real do usuário",
    "scripts.test_crew_volta": "confere processos de fundo enquanto a thread termina um git remote",
    "scripts.video.conferir.test_memoria": "a assinatura do cache variou durante a execução concorrente",
}


def por_nucleo(suite, indice, total, navegador=None):
    grupos = list(suite)
    if navegador:
        conferencia = grupos.pop()
        custos = navegador.pesos(achatar(grupos))
    else:
        if indice == -1:
            return Parte([grupo for grupo in grupos if grupo.nome in SOZINHOS], suite.medidos), None
        grupos = [grupo for grupo in grupos if grupo.nome not in SOZINHOS]
        custos = pesos(achatar(grupos), {"modulos": suite.medidos})
    donos = dividir(custos, total)
    meus = [grupo for grupo in grupos if donos[grupo.nome.removeprefix("navegador ")] == indice]
    if not navegador:
        return Parte(meus, suite.medidos), None
    if indice == 0:
        meus.append(conferencia)
        conferencia = None
    return unittest.TestSuite(meus), conferencia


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
    medidas = carregar_json("tempos.json")
    meus = da_parte(testes, medidas, qual, quantas)
    if not meus:
        raise ValueError(f"a parte {qual} de {quantas} ficou sem nenhum teste")
    sys.stderr.write(f"parte {qual} de {quantas}: {len(meus)} dos {len(testes)} testes\n")
    return Parte([Cronometrada(nome, grupo) for nome, grupo in groupby(meus, modulo)], medidas["modulos"])


if __name__ == "__main__":
    novas = regravar(sys.stdin.read(), carregar_json("tempos.json"))
    TEMPOS.write_text(json.dumps(novas, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
