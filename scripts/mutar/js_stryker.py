import json
import subprocess
from pathlib import Path

from scripts.mutar import diff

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
            mutantes.append({
                "arquivo": arquivo,
                "linha": numero,
                "operador": mutante["mutatorName"],
                "codigo": linhas[numero - 1].strip(),
                "mutacao": _mutado(linhas, mutante),
                "estado": ESTADOS.get(mutante["status"], "nao_rodado"),
            })
    return mutantes


def mutar(pedido):
    pasta = Path(pedido.copia).parent
    cfg, saida = pasta / "stryker.conf.json", pasta / "stryker.json"
    saida.unlink(missing_ok=True)
    cfg.write_text(json.dumps(configuracao(pedido, saida)), encoding="utf-8")
    subprocess.run([str(Path(pedido.raiz, PROGRAMA).resolve()), "run", str(cfg)], cwd=pedido.copia, check=True)
    return None, interpretar(pedido.arquivo, json.loads(saida.read_text(encoding="utf-8")))
