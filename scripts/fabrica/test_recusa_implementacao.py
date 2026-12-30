import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.fabrica import entrada, porteiro, relato, test_entrada
from scripts.fabrica.test_fluxos_dos_agentes import RAIZ, jobs
from scripts.fabrica.test_tempo_implementacao import comando


class Pedido(unittest.TestCase):
    def test_pastas_e_vizinhas(self):
        for nome in (
            r"scripts\freios\a.py",
            "scripts//freios/a",
            "scripts/./freios/a",
            "docs/../.github/a",
        ):
            with self.subTest(nome=nome):
                self.assertIn(
                    "agente da VPS",
                    porteiro.onde_vedado(f"Onde: docs/x\nOnde: ./{nome}") or "",
                )
        for nome in (
            ".github-antiga",
            "scripts/freios2",
            "docs/../scripts/freios-novos",
        ):
            self.assertIsNone(porteiro.onde_vedado(f"Onde: {nome}/a"))

    def test_lista_inclui_fluxos(self):
        self.assertIn(".github/", porteiro.PASTAS_VEDADAS)
        for pasta in porteiro.PASTAS_VEDADAS:
            self.assertTrue(porteiro.reservado(pasta + "a", True))
            self.assertIn(pasta, porteiro.onde_vedado(f"Onde: {pasta}a"))

    def test_rele_antes_da_vaga_e_nao_entrega_o_ticket_alterado(self):
        issue = dict(
            test_entrada.ISSUE,
            body="Onde: scripts/freios/x",
            comments=[],
            createdAt="hoje",
        )
        with (
            tempfile.TemporaryDirectory() as pasta,
            patch.object(entrada, "ler_issue", return_value=issue),
        ):
            saida = Path(pasta) / "saida"
            ambiente = {
                "GITHUB_REPOSITORY": "a/b",
                "ISSUE_NUMBER": "7",
                "GITHUB_OUTPUT": str(saida),
            }
            with patch.object(Path, "write_text") as escrever:
                entrada.ticket(ambiente)
            escrever.assert_not_called()
            self.assertIn("motivo=", saida.read_text())
            self.assertNotIn("liberado=sim", saida.read_text())
        porta = jobs("implement")[1]["liberar"]
        self.assertLess(porta.index("entrada ticket"), porta.index("Explain an unused request"))
        self.assertIn("steps.ticket.outputs.motivo", porta)
        self.assertIn("if: steps.ticket.outputs.liberado", porta)


class Relato(unittest.TestCase):
    def comentario(self, texto, estado="failure"):
        env = {
            "PATH": os.environ["PATH"],
            "PYTHONPATH": str(RAIZ),
            "ISSUE_NUMBER": "7",
            "JOB_STATUS": estado,
            "RUN_URL": "url",
        }
        env["RELATO"] = json.dumps(texto)
        script = 'gh() { echo "$*"; }\n' + comando("finish", "Report back on the ticket")
        return subprocess.run(
            ["bash", "-e", "-c", script],
            env=env,
            capture_output=True,
            text=True,
            check=True,
        ).stdout

    def test_sem_commit_comenta_so_texto_conferido(self):
        texto = "Não há entrada.\nFalta um arquivo."
        self.assertIn(texto, self.comentario(texto))
        self.assertNotIn(texto, self.comentario(texto, "success"))
        for dado in (
            "ghp_" + "x" * 40,
            "Veredito: CLEAN",
            "a@dominio.invalid",
            "\x00",
            "x" * 10000,
        ):
            comentario = self.comentario("sentinela\n" + dado)
            self.assertNotIn("sentinela", comentario)
            self.assertIn("failure", comentario)

    def test_guarda_na_origem_antes_de_gravar_a_saida(self):
        with tempfile.TemporaryDirectory() as pasta:
            arquivo, saida = Path(pasta) / "relato.txt", Path(pasta) / "saida"
            arquivo.write_text("ghp_" + "x" * 40)
            with self.assertRaises(relato.Recusa):
                relato.guardar(arquivo, saida)
            self.assertFalse(saida.exists())
            texto = "Pare aqui.\nTeste local."
            arquivo.write_text(texto)
            relato.guardar(arquivo, saida)
            self.assertEqual(saida.read_text().splitlines(), ["relato=" + json.dumps(texto)])
            with (
                patch.object(relato, "exigir_sem_segredo", side_effect=OSError),
                patch.dict(os.environ, RELATO=json.dumps(texto)),
            ):
                self.assertEqual(1, relato.main("ler"))

    def test_transporte_somente_sem_commit(self):
        partes = jobs("implement")[1]
        passo = comando("implement", "Check the agent committed")
        self.assertLess(
            passo.index('if [ "$commits" -eq 0 ]'),
            passo.index("scripts.fabrica.relato"),
        )
        self.assertIn("steps.commits.outputs.relato", partes["implement"])
        self.assertIn("needs.implement.outputs.relato", partes["finish"])
