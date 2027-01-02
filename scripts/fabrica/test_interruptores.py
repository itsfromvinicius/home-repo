import json
import re
import unittest

import yaml

from scripts.fabrica import estado
from scripts.fabrica.test_fluxos_dos_agentes import DE_PR, FLUXOS, RAIZ, jobs

LIGADA = "    if: vars.FABRICA_AGENTES == 'ligada'"


def condicao(nome, rotulo):
    if nome == "explore":
        return LIGADA + " && github.event_name == 'issues' && startsWith(github.event.label.name, 'agent:')\n"
    if nome in DE_PR:
        ligadas = "vars.FABRICA_AGENTES == 'ligada'"
        ligadas += " && vars.FABRICA_REVISAO == 'ligada'" if nome == "implement-pr" else ""
        antigo = f"github.event_name == 'pull_request' && vars.FABRICA_AMBIENTE == '' && github.event.label.name == '{rotulo}'"
        novo = (
            "github.event_name == 'workflow_dispatch' && vars.FABRICA_AMBIENTE != '' && github.ref == 'refs/heads/main'"
        )
        return f"    if: >-\n      {ligadas}\n      && (({antigo})\n        || ({novo}))\n"
    return f"{LIGADA} && github.event.label.name == '{rotulo}'\n"


def chaves_da_fila(nome):
    arquivo = f"agent-{'etapa' if nome == 'explore' else nome}.yml"
    dados = yaml.safe_load((RAIZ / ".github/workflows" / arquivo).read_text(encoding="utf-8"))
    job = dados["jobs"]["liberar"]
    geral = {**dados.get("env", {}), **job.get("env", {})}
    return [{**geral, **passo.get("env", {})}.get("FABRICA_FILA") for passo in job["steps"]]


class Interruptores(unittest.TestCase):
    def test_nada_roda_desligado_nem_antes_do_porteiro(self):
        for nome, rotulo in FLUXOS.items():
            _, partes = jobs(nome)
            with self.subTest(nome=nome):
                self.assertIn(condicao(nome, rotulo), partes["liberar"])
                self.assertLess(partes["liberar"].index("entrada liberar"), partes["liberar"].index("FACTORY_PAT"))
                self.assertIn("${{ vars.FABRICA_FILA }}", chaves_da_fila(nome))
                self.assertRegex(
                    "".join(partes.values()),
                    r"\n    if: github\.run_attempt == 1 && needs\.liberar\.outputs\.liberado( && [^|\n]+)?\n",
                )

    def test_cada_etapa_so_dispara_ligada_e_pela_propria_etiqueta(self):
        texto = (RAIZ / ".github/workflows" / estado.FLUXO).read_text(encoding="utf-8")
        lista = re.search(
            rf"{re.escape(LIGADA)} && contains\(fromJSON\('(.*?)'\), github\.event\.label\.name\)\n"
            r"    uses: \./\.github/workflows/agent-etapa\.yml\n",
            texto,
        )
        self.assertCountEqual(estado.ETAPAS, json.loads(lista[1]))
