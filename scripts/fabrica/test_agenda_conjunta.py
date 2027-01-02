import unittest
from datetime import datetime, timezone
from itertools import product
from unittest.mock import patch

from scripts.fabrica import passo, test_cota_etapa
from scripts.fabrica.test_fluxos_dos_agentes import jobs
from scripts.fabrica.test_passo import FUSAO, HEAD, GitHub, simulado


class AgendaConjunta(unittest.TestCase):
    def test_um_agendamento_dois_destinos(self):
        texto, partes = jobs("promote-queued")
        self.assertEqual(texto.count("- cron:"), 2)
        so_da_vps = "github.event.schedule != '2,12,22,32,42,52 * * * *'"
        self.assertIn(f"({so_da_vps} || vars.FABRICA_VPS == 'ligada')", partes["listar"])
        for nome in ("promote", "etapas"):
            self.assertIn(f"{so_da_vps}\n", partes[nome])
        self.assertEqual(set(partes), {"promote", "listar", "retomar", "etapas"})
        for nome in ("listar", "etapas"):
            self.assertIn("github.event_name == 'schedule'", partes[nome])
            self.assertNotIn("needs:", partes[nome])
        self.assertIn("needs: listar", partes["retomar"])
        self.assertIn("ACAO: agenda", partes["retomar"])
        self.assertIn("group: agent-loop-${{ matrix.pr.ramo }}", partes["retomar"])
        self.assertIn("group: fabrica-reserva-etapa", partes["etapas"])
        for nome, comando in (("etapas", "cota_etapa promover"), ("retomar", "passo")):
            linha = f"run: python3 -m scripts.fabrica.{comando}\n"
            self.assertIn(linha, partes[nome])
            self.assertEqual(texto.count(linha), 1)

    def test_duas_ordens_e_repeticao_da_rodada(self):
        for ordem, clean in product(("cp", "pc"), (True, False)):
            with self.subTest(ordem=ordem, clean=clean):
                self.rodada(ordem, clean)

    def rodada(self, ordem, clean):
        cota = test_cota_etapa.Cota()
        cota.setUp()
        for numero in (7, 8):
            cota.recusar(numero, cota.agora + 60)
        cota.agora += 60
        api = simulado(revisoes=None if clean else [])
        api.recursos["issues/12/events"] = GitHub().eventos
        api.recursos["issues/12/events"][0]["created_at"] = datetime.now(timezone.utc).isoformat()
        for fluxo in ("agent-review", "agent-implement-pr"):
            rota = f"actions/workflows/{fluxo}.yml/runs?branch=agent/issue-7-99&event=pull_request&per_page=100&page=1"
            api.recursos[rota] = {"workflow_runs": []}
        esperado = FUSAO if clean else ("pr", "edit", "12", "--add-label", "agent:review")

        def agenda():
            passo.main(dict(ACAO="agenda", PR=12, HEAD_SHA=HEAD, LIGADA="true"))

        destinos = {"c": cota.ciclo, "p": agenda}
        with (
            patch.object(passo, "Cliente", return_value=api),
            patch.object(passo.entrada, "permissao_por_id", return_value="write"),
            patch.object(passo, "exigir", api.gh),
        ):
            for _ in range(2):
                for destino in ordem:
                    destinos[destino]()
                self.assertEqual(cota.emitidos, [7])
                self.assertEqual(api.efeitos, [esperado])
                self.assertEqual(cota.fila[8], {"agent:explore-queued"})
