import json
import os
import posixpath
import shlex
import time
from pathlib import Path

from scripts.mutar import diff, ligados, ordem

FALHOU = "falhou sem mutante"
DEMOROU = ordem.DEMOROU
PARTE_DO_PRAZO = 0.2
PARTE_SEM_PROPRIO = 0.5
MINIMO_DO_ENSAIO_S = 30


def _nomes_proprios(arquivo):
    *pastas, base = posixpath.splitext(arquivo)[0].split("/")
    nomes = set()
    for corte in range(len(pastas) + 1):
        for nome in (base, "_".join([*pastas[corte:], base])):
            proprios = (f"test_{nome}", f"{nome}.test", f"{nome}.spec")
            nomes |= {"/".join([*pastas[:corte], proprio]) for proprio in proprios}
    return nomes


def obrigatorios(arquivo, testes, mudados):
    nomes = _nomes_proprios(arquivo)
    exatos = [t for t in testes if posixpath.splitext(t)[0] in nomes]
    proprios = exatos or [t for t in testes if ligados._homonimo(t, arquivo)]
    return [t for t in testes if t in proprios or t in mudados]


def motivo(ruim):
    return DEMOROU if ruim.codigo is None else FALHOU


def fim_do_ensaio(fim, segundos):
    agora = time.monotonic()
    folga = max(MINIMO_DO_ENSAIO_S, 3 * segundos + 10)
    return min(fim, agora + min(folga, max((fim - agora) / 2, 1.5 * segundos)))


def orcamento(segundos, tem_proprio):
    return max(0.0, segundos) * (PARTE_DO_PRAZO if tem_proprio else PARTE_SEM_PROPRIO)


def _ler_selecao(caminho):
    try:
        return json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def coletar(alvo, segundos, executar):
    testes, proprios = alvo.testes, alvo.obrigatorios
    selecao = Path(os.environ[ordem.PASTA], ordem.nome_da_selecao(alvo.arquivo))
    fora, prazo = {}, orcamento(segundos, bool(proprios))
    while True:
        ficam = [t for t in testes if t not in fora]
        if not ficam:
            return fora, 0, None
        selecao.unlink(missing_ok=True)
        ambiente = {ordem.COLETAR: "1", ordem.OBRIGATORIOS: json.dumps(proprios), ordem.ORCAMENTO: str(prazo)}
        exportar = "".join(f"export {nome}={shlex.quote(valor)}; " for nome, valor in ambiente.items())
        gasto, ruim = executar(exportar, ficam)
        feito = _ler_selecao(selecao)
        fora |= feito.get("fora", {})
        culpado = feito.get("rodando")
        if not ruim or ruim.codigo is None or not culpado:
            return fora, feito.get("segundos", gasto), ruim
        fora[culpado] = FALHOU
        prazo = max(0.0, prazo - gasto)


def triar_js(testes, proprios, segundos, executar):
    fora, prazo = {}, orcamento(segundos, bool(proprios))
    gasto = dos_que_ficam = 0.0
    for teste in testes:
        if teste in proprios:
            continue
        resto = prazo - gasto
        if resto <= 0:
            fora[teste] = ordem.SEM_PRAZO
            continue
        limite = min(resto, ordem.teto(prazo))
        durou, ruim = executar(teste, time.monotonic() + limite)
        gasto += durou
        if ruim:
            cortado = DEMOROU if limite < resto else ordem.SEM_PRAZO
            fora[teste] = cortado if ruim.codigo is None else FALHOU
        else:
            dos_que_ficam += durou
    return fora, dos_que_ficam


def culpados(saida, candidatos):
    nomes = {t: posixpath.splitext(t)[0].replace("/", ".") for t in candidatos if Path(t).suffix in diff.PYTHON}
    falhas = [linha for linha in saida.splitlines() if linha.startswith(("ERROR: ", "FAIL: "))]
    achados = [t for t, nome in nomes.items() if any(f"({nome}." in f or f".{nome})" in f for f in falhas)]
    return achados or list(candidatos)
