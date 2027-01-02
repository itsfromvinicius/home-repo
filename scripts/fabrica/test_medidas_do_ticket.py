import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.fabrica import entrada, medidas_do_ticket

REPO = "dono/repo"
VERDE = {"databaseId": 41, "conclusion": "success", "headBranch": "main", "event": "push"}
REGISTRO = (
    "Testes (1 de 5)\tTestes\t2027-01-01T00:00:00Z tempo-de-modulo scripts.a.test_a 1.50\n"
    "Testes (1 de 5)\tTestes\t2027-01-01T00:00:01Z outra linha que não interessa\n"
    "Testes do X\tTestes\t2027-01-01T00:00:02Z tempo-de-modulo navegador scripts.b 9.00\n"
    "Testes (2 de 5)\tTestes\t2027-01-01T00:00:03Z tempo-de-modulo scripts.c.test_c 0.25\n"
)
MEDIDAS = "41\ntempo-de-modulo scripts.a.test_a 1.50\ntempo-de-modulo scripts.c.test_c 0.25\n"


class GhFalso:
    def __init__(self, rodadas=(VERDE,), registro=REGISTRO, falha=None):
        self.rodadas, self.registro, self.falha = list(rodadas), registro, falha
        self.chamadas = []

    def __call__(self, argv, **opcoes):
        self.chamadas.append(argv)
        self.opcoes = opcoes
        if self.falha:
            raise self.falha
        saida = json.dumps(self.rodadas) if argv[:3] == ["gh", "run", "list"] else self.registro
        return subprocess.CompletedProcess(argv, 0, stdout=saida, stderr="")


class MedidasDoTicket(unittest.TestCase):
    def anexar(self, texto, gh):
        with tempfile.TemporaryDirectory() as pasta, mock.patch.object(medidas_do_ticket.subprocess, "run", gh):
            final = medidas_do_ticket.anexar(texto, REPO, Path(pasta))
            arquivo = Path(pasta) / "ticket-tempos.txt"
            return final, arquivo.read_text(encoding="utf-8") if arquivo.exists() else None

    def test_pedido_que_cita_tempos_recebe_so_as_medidas(self):
        for citado in ("Regravar scripts/freios/tempos.json.", "Rode python -m scripts.freios.partes."):
            with self.subTest(citado=citado):
                gh = GhFalso()
                final, gravado = self.anexar(citado + "\n", gh)
                self.assertEqual(MEDIDAS, gravado)
                self.assertTrue(final.startswith(citado))
                self.assertIn("ticket-tempos.txt", final)
                self.assertIn("rodada 41", final)
                self.assertIn(["gh", "run", "view", "41", "--repo", REPO, "--log"], gh.chamadas)

    def test_a_busca_pede_a_ultima_rodada_verde_de_push_na_main(self):
        gh = GhFalso()
        self.anexar("tempos.json", gh)
        busca = " ".join(gh.chamadas[0])
        for trecho in ("--workflow freios.yml", "--branch main", "--event push", "--status success", "--limit 1"):
            self.assertIn(trecho, busca)

    def test_a_leitura_tem_prazo_e_erro_do_gh_vira_excecao(self):
        gh = GhFalso()
        self.anexar("tempos.json", gh)
        pedidas = {nome: gh.opcoes[nome] for nome in ("capture_output", "text", "check", "timeout")}
        self.assertEqual({"capture_output": True, "text": True, "check": True, "timeout": 120}, pedidas)

    def test_pedido_comum_nao_baixa_nada(self):
        gh = GhFalso()
        self.assertEqual(("Corrigir o botão.\n", None), self.anexar("Corrigir o botão.\n", gh))
        self.assertEqual([], gh.chamadas)

    def test_rodada_vermelha_ou_de_outro_ramo_ou_evento_nao_serve(self):
        for troca in ({"conclusion": "failure"}, {"headBranch": "outro"}, {"event": "pull_request"}):
            with self.subTest(troca=troca):
                gh = GhFalso(rodadas=[VERDE | troca])
                final, gravado = self.anexar("tempos.json\n", gh)
                self.assertIsNone(gravado)
                self.assertIn("Não há medidas do CI", final)
                self.assertEqual(1, len(gh.chamadas))

    def test_sem_rodada_ou_sem_medida_o_pedido_diz_isso(self):
        for gh in (GhFalso(rodadas=[]), GhFalso(registro="nada medido\n")):
            with self.subTest(registro=gh.registro):
                final, gravado = self.anexar("tempos.json\n", gh)
                self.assertIsNone(gravado)
                self.assertIn("Não há medidas do CI", final)

    def test_falha_de_leitura_nao_derruba_o_pedido(self):
        for falha in (
            subprocess.CalledProcessError(1, "gh"),
            subprocess.TimeoutExpired("gh", 1),
            FileNotFoundError("gh"),
        ):
            with self.subTest(falha=falha), mock.patch.object(medidas_do_ticket.sys, "stderr"):
                final, gravado = self.anexar("tempos.json\n", GhFalso(falha=falha))
                self.assertIsNone(gravado)
                self.assertTrue(final.startswith("tempos.json\n"))
                self.assertIn("Não há medidas do CI", final)


class PelaEntrada(unittest.TestCase):
    def ticket(self, corpo, vedado=""):
        issue = {"number": 7, "title": "Título", "body": corpo, "comments": []}
        with tempfile.TemporaryDirectory() as pasta:
            destino = Path(pasta)
            ambiente = {"GITHUB_REPOSITORY": REPO, "ISSUE_NUMBER": "7", "FABRICA_FILA": "ligada"}
            ambiente["GITHUB_OUTPUT"] = str(destino / "saida")
            with (
                mock.patch.object(entrada, "ler_issue", return_value=issue),
                mock.patch.object(entrada.porteiro, "onde_vedado", return_value=vedado),
                mock.patch.object(entrada, "Path", lambda _caminho: destino / "ticket.md"),
                mock.patch.object(medidas_do_ticket.subprocess, "run", GhFalso()),
            ):
                entrada.ticket(ambiente)
            return {um.name: um.read_text(encoding="utf-8") for um in destino.iterdir()}

    def test_o_ticket_aceito_leva_a_frase_e_o_arquivo(self):
        arquivos = self.ticket("Regravar tempos.json")
        self.assertIn("rodada 41", arquivos["ticket.md"])
        self.assertEqual(MEDIDAS, arquivos["ticket-tempos.txt"])

    def test_o_ticket_recusado_nao_baixa_medidas(self):
        self.assertEqual(["saida"], list(self.ticket("Regravar tempos.json", vedado="pasta fechada")))


if __name__ == "__main__":
    unittest.main()
