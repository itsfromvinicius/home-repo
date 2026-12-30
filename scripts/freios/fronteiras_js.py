import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from scripts.freios.dependencias import pasta_comum
from scripts.freios.fronteiras_mapa import entradas_js, pastas_js

PROGRAMA = Path(__file__).resolve().parent / "node_modules/dependency-cruiser/bin/dependency-cruiser.mjs"
MENOS_COLETA_DE_LIXO = "--max-semi-space-size=64"


def _regra(modulo, dentro, livres):
    destino = {"path": dentro, **({"pathNot": livres} if livres else {})}
    return {"name": modulo, "severity": "error", "from": {"pathNot": dentro}, "to": destino}


def configuracao(caminhos, entradas, prefixos):
    juntos = {modulo: [f"^{re.escape(inicio)}" for inicio in inicios] for modulo, inicios in prefixos.items()}
    de_prefixo = [inicio for inicios in juntos.values() for inicio in inicios]
    livres = {
        modulo: [f"^{re.escape(entrada)}$" for entrada in entradas_js(modulo, entradas, prefixos)]
        for modulo in (*pastas_js(caminhos), *prefixos)
    }
    regras = [{"name": "ciclo", "severity": "error", "from": {}, "to": {"circular": True}}]
    regras += [_regra(p, [f"^{re.escape(p)}/[^/]+$"], livres[p] + de_prefixo) for p in pastas_js(caminhos)]
    regras += [_regra(modulo, inicios, livres[modulo]) for modulo, inicios in juntos.items()]
    return {"forbidden": regras, "options": {"doNotFollow": {"path": "node_modules"}, "tsPreCompilationDeps": True}}


def instalado():
    return PROGRAMA.is_file() and shutil.which("node") is not None


def rodar(repositorio, raiz, arquivo, alvos):
    compilado = pasta_comum(repositorio) / "freios-dependencias" / "node-compilado"
    ambiente = {**os.environ, "NODE_COMPILE_CACHE": str(compilado)}
    comando = [
        "node",
        MENOS_COLETA_DE_LIXO,
        str(PROGRAMA),
        "--config",
        str(arquivo),
        "--output-type",
        "json",
        "--",
        *alvos,
    ]
    return subprocess.run(
        comando, cwd=raiz, env=ambiente, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False
    )


def violacoes(resposta):
    resumo = json.loads(resposta.stdout)["summary"]
    if not resumo["totalCruised"]:
        raise ValueError("nenhum arquivo foi lido")
    return [(v["from"], v["to"], v["rule"]["name"]) for v in resumo["violations"]]
