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
        self.item = {"number": 3, "state": "closed", "state_reason": "completed"}
        self.pr = {
            "merged_at": "hoje",
            "merge_commit_sha": "abc",
            "base": {"ref": "main", "repo": {"full_name": "dono/repo"}},
            "head": {"ref": "agent/issue-3-99", "repo": {"full_name": "dono/repo"}},
            "body": "Built unattended by [this run](https://github.com/dono/repo/actions/runs/99).",
        }
        self.gh.recursos["issues/3/events"] = [{"event": "closed", "commit_id": "abc"}]
        self.gh.recursos["commits/abc/pulls"] = [self.pr]

    def test_so_fechamento_concluido(self):
        self.assertTrue(divisao.mesclada(self.gh, self.item))
        for estado in ("aberta", "open"):
            self.assertFalse(divisao.mesclada(self.gh, dict(self.item, state=estado)))
        for motivo in ("cancelled", "not_planned"):
            self.assertFalse(divisao.mesclada(self.gh, dict(self.item, state_reason=motivo)))

    def test_exige_mesmo_merge_repositorio_e_base(self):
        for chave, alvo in (
            ("merge_commit_sha", self.pr),
            ("ref", self.pr["base"]),
            ("full_name", self.pr["base"]["repo"]),
        ):
            for outro in ("000", "zzz"):
                with self.subTest(chave=chave, outro=outro), patch.dict(alvo, {chave: outro}):
                    self.assertFalse(divisao.mesclada(self.gh, self.item))

    def test_nao_toma_outro_evento_por_fechamento(self):
        self.gh.recursos["commits/outro/pulls"] = []
        for evento in ("assigned", "reopened"):
            self.gh.recursos["issues/3/events"] = [
                {"event": "closed", "commit_id": "abc"},
                {"event": evento, "commit_id": "outro"},
            ]
            self.assertTrue(divisao.mesclada(self.gh, self.item))

    def test_pula_eventos_e_prs_de_fora_antes_da_referencia_certa(self):
        self.gh.recursos["issues/3/events"] = [{"event": "closed", "commit_id": None}]
        self.gh.recursos["pulls/9"] = self.pr
        rota = "issues/3/timeline"
        referencia = {"number": 9, "pull_request": {"url": "https://api.github.com/repos/dono/repo/pulls/9"}}
        valido = {"event": "cross-referenced", "source": {"issue": referencia}}
        for evento in ("assigned", "renamed"):
            self.gh.recursos[rota] = [dict(valido, event=evento)]
            self.assertFalse(divisao.mesclada(self.gh, self.item))
            self.gh.recursos[rota].append(valido)
            self.assertTrue(divisao.mesclada(self.gh, self.item))
        for repo in ("aaa/repo", "zzz/repo"):
            outra = dict(referencia, pull_request={"url": f"https://api.github.com/repos/{repo}/pulls/9"})
            self.gh.recursos[rota] = [dict(valido, source={"issue": outra})]
            self.assertFalse(divisao.mesclada(self.gh, self.item))
            self.gh.recursos[rota].append(valido)
            self.assertTrue(divisao.mesclada(self.gh, self.item))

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
