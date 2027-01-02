import json
import subprocess
import time
from dataclasses import replace
from pathlib import Path

from scripts.mutar import diff, processos
from scripts.mutar.pedido import CONTAGEM_S

ESTADOS = {"Killed": "morto", "Timeout": "morto", "Survived": "vivo", "NoCoverage": "vivo"}
ESTADOS |= {"CompileError": "invalido", "RuntimeError": "invalido", "Ignored": "invalido"}
PROGRAMA = "scripts/mutar/node_modules/.bin/stryker"


def configuracao(pedido, saida):
    return {
        "mutate": [f"{pedido.arquivo}:{inicio}-{fim}" for inicio, fim in diff.intervalos(pedido.linhas)],
        "testRunner": "command",
        "commandRunner": {"command": pedido.comando},
        "coverageAnalysis": "off",
        "reporters": ["json"],
        "jsonReporter": {"fileName": str(saida)},
        "timeoutMS": int(pedido.limite_s * 1000),
    }


def _mutado(linhas, mutante):
    inicio, fim = mutante["location"]["start"], mutante["location"]["end"]
    antes = linhas[inicio["line"] - 1][: inicio["column"] - 1]
    depois = linhas[fim["line"] - 1][fim["column"] - 1 :]
    return (antes + mutante.get("replacement", "") + depois).strip().replace("\n", " ")


def interpretar(arquivo, relatorio):
    mutantes = []
    for dados in relatorio["files"].values():
        linhas = dados["source"].split("\n")
        for mutante in dados["mutants"]:
            numero = mutante["location"]["start"]["line"]
            por_tempo = {"por_tempo": True} if mutante["status"] == "Timeout" else {}
            mutantes.append(
                por_tempo
                | {
                    "arquivo": arquivo,
                    "linha": numero,
                    "ate": mutante["location"]["end"]["line"],
                    "operador": mutante["mutatorName"],
                    "codigo": linhas[numero - 1].strip(),
                    "mutacao": _mutado(linhas, mutante),
                    "estado": ESTADOS.get(mutante["status"], "nao_rodado"),
                }
            )
    return mutantes


def _rodar(pedido):
    pasta = Path(pedido.copia).parent
    cfg, saida = pasta / "stryker.conf.json", pasta / "stryker.json"
    saida.unlink(missing_ok=True)
    cfg.write_text(json.dumps(configuracao(pedido, saida)), encoding="utf-8")
    comando = [str(Path(pedido.raiz, PROGRAMA).resolve()), "run", str(cfg)]
    inicio = time.monotonic()

    def andamento():
        pedido.avisar(f"andamento: {pedido.arquivo}: Stryker há {time.monotonic() - inicio:.0f} s")

    if inicio >= pedido.fim:
        return None
    codigo = processos.rodar_motores([(comando, pedido.copia)], pedido.fim, andamento, capturar=False)[0].codigo
    if codigo is None:
        return None
    if codigo:
        raise subprocess.CalledProcessError(codigo, comando)
    return interpretar(pedido.arquivo, json.loads(saida.read_text(encoding="utf-8")))


def _contar(pedido):
    try:
        mutantes = _rodar(replace(pedido, comando="true", fim=pedido.fim + CONTAGEM_S))
    except (OSError, subprocess.CalledProcessError) as erro:
        mutantes = None
        pedido.avisar(f"andamento: {pedido.arquivo}: a contagem falhou: {erro}")
    if mutantes is None:
        pedido.problemas.append(f"não contei os mutantes de {pedido.arquivo}")
        return []
    return [m | {"estado": "invalido" if m["estado"] == "invalido" else "nao_rodado"} for m in mutantes]


def mutar(pedido):
    mutantes = _rodar(pedido)
    if mutantes is None:
        pedido.problemas.append(
            f"PARCIAL: prazo interno: os mutantes de {pedido.arquivo} não rodaram (Stryker não grava parcial)"
        )
        mutantes = _contar(pedido)
    return None, mutantes
