import re
import unittest
from itertools import product
from pathlib import Path

from scripts.fabrica.test_fluxos_dos_agentes import jobs
from scripts.fabrica.test_gatilho_da_principal import vale

RAIZ = Path(__file__).resolve().parents[2]
UNIDADE = RAIZ / "scripts/fabrica/relogio/fabrica-relogio.service"
EVENTOS = {"schedule": True, "workflow_dispatch": True, "issues": False, "workflow_run": False}


class Relogio(unittest.TestCase):
    def test_rodada_agendada_e_disparada_tem_as_mesmas_travas(self):
        _, partes = jobs("promote-queued")
        ligado = {
            "vars.FABRICA_AGENTES": "ligada",
            "vars.FABRICA_REVISAO": "ligada",
            "github.ref_name": "main",
            "github.event.repository.default_branch": "main",
        }
        travas = {
            "listar": [{"vars.FABRICA_AGENTES": ""}, {"vars.FABRICA_REVISAO": ""}, {"github.ref_name": "ramo"}],
            "etapas": [{"vars.FABRICA_AGENTES": ""}, {"github.ref_name": "ramo"}],
        }
        for job, desligamentos in travas.items():
            condicao = re.search(r"^    if: >-\n((?:      .*\n)+)", partes[job], re.MULTILINE)[1].strip()
            for evento, esperado in EVENTOS.items():
                with self.subTest(job=job, evento=evento):
                    self.assertEqual(esperado, vale(condicao, {**ligado, "github.event_name": evento}))
            for evento, trava in product(("schedule", "workflow_dispatch"), desligamentos):
                with self.subTest(job=job, evento=evento, trava=trava):
                    self.assertFalse(vale(condicao, {**ligado, "github.event_name": evento, **trava}))

    def test_o_relogio_so_dispara_fluxos_que_aceitam_disparo(self):
        texto = UNIDADE.read_text(encoding="utf-8")
        fluxos = re.findall(r"^ExecStart=\S+ workflow run (\S+)", texto, re.MULTILINE)
        self.assertEqual(texto.count("ExecStart="), len(fluxos))
        self.assertTrue(fluxos)
        for nome in fluxos:
            with self.subTest(fluxo=nome):
                fluxo = (RAIZ / ".github/workflows" / nome).read_text(encoding="utf-8")
                gatilhos = fluxo.split("\non:\n")[1].split("\npermissions:")[0]
                self.assertIn("  workflow_dispatch:", gatilhos.splitlines())
