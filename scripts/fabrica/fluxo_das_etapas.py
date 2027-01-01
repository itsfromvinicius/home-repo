import json
from pathlib import Path

TABELA = Path(__file__).with_name("etapas.json")
CATALOGO = json.loads(TABELA.read_text(encoding="utf-8"))
FLUXO = "agent-etiqueta.yml"
ANTIGOS = {nome.replace(":", "-") + ".yml": nome for nome in CATALOGO}


def etapa_da(execucao):
    fluxo = execucao.get("path", "").split("/")[-1]
    return execucao["display_title"].split(" #")[0] if fluxo == FLUXO else ANTIGOS.get(fluxo)
