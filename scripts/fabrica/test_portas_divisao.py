import json
import runpy
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from scripts.fabrica import divisao, tickets
from scripts.fabrica.test_divisao import BLOQUEIOS, DONO, PAI, GitHub, Recusa
from scripts.freios.test_github_api import Servidor


class Mescla(unittest.TestCase):
    def setUp(self):
        self.gh = GitHub()

    def test_so_fechamento_concluido(self):
        for estado, motivo in (("open", "completed"), ("closed", "not_planned"), ("closed", "cancelled")):
            item = dict(number=3, state=estado, state_reason=motivo, closed_at="2026-12-30T09:54:43Z")
            self.assertIsNone(divisao.prova_da_pr(self.gh, item))

    def test_filha_manual_exige_estado_fechado(self):
        self.gh.recursos["issues/4"] = {"parent_issue_url": "https://api.github.com/repos/dono/repo/issues/2"}
        for estado in ("aberta", "open"):
            self.gh.recursos[BLOQUEIOS] = [{"state": estado}]
            self.assertFalse(divisao.livre(self.gh, "manual", 4))


class Porta(unittest.TestCase):
    def setUp(self):
        pasta = Path(self.enterContext(TemporaryDirectory()))
        self.gh = GitHub()
        self.evento = {
            "issue": self.gh.recursos[PAI],
            "sender": DONO,
            "action": "labeled",
            "label": {"name": divisao.ETIQUETA},
        }
        self.arquivo = pasta / "evento.json"
        self.saida = pasta / "saida"
        self.ambiente = {
            "GITHUB_REPOSITORY": self.gh.repositorio,
            "GITHUB_EVENT_PATH": str(self.arquivo),
            "GITHUB_OUTPUT": str(self.saida),
            "GITHUB_RUN_ATTEMPT": "1",
            "FABRICA_DIVISAO": "ligada",
            "RUNNER_TEMP": str(pasta),
            "FABRICA_TETO": "5",
        }

    def test_teto_inclui_a_ultima_vaga_e_considera_o_modo_da_fila(self):
        for modo in ("ligada", "desligada"):
            self.ambiente["FABRICA_FILA"] = modo
            for total in (4, 5, 6):
                self.preparar(total, modo)
        self.assertEqual(self.saida.read_text().splitlines(), ["modelo=sim"] * 4)

    def preparar(self, total, modo):
        with patch.object(tickets.entrada, "execucoes_de_hoje", return_value=total) as contar:
            if total == 6:
                with self.assertRaisesRegex(Recusa, "teto"):
                    tickets.preparar(self.ambiente, self.evento["issue"], [])
            else:
                tickets.preparar(self.ambiente, self.evento["issue"], [])
            contar.assert_called_once_with(self.gh.repositorio, modo == "ligada", 6, 1)

    def test_conta_a_execucao_atual_e_desconta_modelo_pulado(self):
        fluxo = "agent-tickets.yml"
        workflow = (tickets.entrada.PASTA / fluxo).read_text()
        self.assertIn("  modelo:\n    name: tickets\n", workflow)
        concluidas = [{"path": fluxo, "conclusion": "success", "id": i} for i in range(1, 7)]
        atual = {"path": fluxo, "conclusion": None, "id": 7}

        def consultar(rota, *args):
            if "/workflows/" in rota:
                return [{"workflow_runs": [atual, *concluidas]}]
            return {"jobs": [{"name": "tickets", "conclusion": "skipped" if "/1/" in rota else "success"}]}

        with (
            patch.object(tickets.entrada, "fluxos_da_casa", return_value=[fluxo]),
            patch.object(tickets.entrada, "gh", consultar),
        ):
            with self.assertRaisesRegex(Recusa, "teto"):
                tickets.preparar(self.ambiente, self.evento["issue"], [])
            concluidas.pop()
            tickets.preparar(self.ambiente, self.evento["issue"], [])
        self.assertEqual(self.saida.read_text(), "modelo=sim\n")

    def test_so_ligada_abre_a_porta(self):
        for estado in ("desligada", "zzz"):
            self.ambiente["FABRICA_AGENTES"] = estado
            with self.assertRaisesRegex(Recusa, "Fábrica está desligada"):
                tickets.processar(self.ambiente, self.gh, self.evento, "preparar")

    def test_ignora_outros_eventos_etiquetas_e_reexecucoes(self):
        for campo, valores in (
            ("action", ("closed", "unlabeled")),
            ("label", ("agent:a", "agent:z")),
            ("tentativa", ("0", "2")),
        ):
            for valor in valores:
                evento = dict(self.evento)
                ambiente = dict(self.ambiente)
                if campo == "tentativa":
                    ambiente["GITHUB_RUN_ATTEMPT"] = valor
                else:
                    evento[campo] = {"name": valor} if campo == "label" else valor
                self.arquivo.write_text(json.dumps(evento))
                tickets.rodar(ambiente, self.gh, "publicar")
                self.assertFalse(self.gh.efeitos)

    def test_so_retira_a_etiqueta_exata_ao_publicar(self):
        self.arquivo.write_text(json.dumps(self.evento))
        for nome in ("agent:a", "agent:z"):
            self.gh.recursos[PAI]["labels"] = [{"name": nome}]
            with patch.object(tickets, "processar"):
                tickets.rodar(self.ambiente, self.gh, "publicar")
            self.assertFalse(self.gh.efeitos)

    def test_outra_fase_nao_retira_etiqueta(self):
        self.arquivo.write_text(json.dumps(self.evento))
        with patch.object(tickets, "processar"):
            for fase in ("preparar", "revisar"):
                tickets.rodar(self.ambiente, self.gh, fase)
                self.assertFalse(self.gh.efeitos)

    def test_importar_nao_inicia_a_publicacao(self):
        for nome in ("__importado__", "tickets"):
            with patch("scripts.freios.github_api.Cliente", side_effect=self.fail):
                runpy.run_path(tickets.__file__, run_name=nome)

    def test_fase_da_linha_de_comando(self):
        self.arquivo.write_text(json.dumps(self.evento))
        with Servidor({}) as servidor:
            ambiente = dict(self.ambiente, GITHUB_API_URL=servidor.url, GH_TOKEN="teste")
            subprocess.run(
                [sys.executable, "-m", "scripts.fabrica.tickets", "preparar"], env=ambiente, check=True, timeout=10
            )
            self.assertEqual(self.saida.read_text(), "recusa=sim\n")
            self.assertFalse(servidor.pedidos)
