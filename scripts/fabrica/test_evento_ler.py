import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from scripts.fabrica import entrega, evento_ler, ler_issue


class Recibo(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.numero = evento_ler.ANTERIOR + 1
        self.evento = {
            "id": self.numero,
            "event": "labeled",
            "actor": {"id": evento_ler.DONO},
            "label": {"name": ler_issue.ETIQUETA},
        }
        self.arquivo = self.pasta / f"{self.numero}.jsonl"
        self.origem = self.enterContext(mock.patch.object(evento_ler, "consultar", side_effect=AssertionError))

    def test_antigo_retirado_outro_ator_ou_etiqueta_nao_disparam(self):
        for mudanca in (
            {"id": evento_ler.ANTERIOR},
            {"event": "unlabeled"},
            {"actor": {"id": 1}},
            {"label": {"name": "agent:implement"}},
        ):
            evento_ler.consumir(self.pasta, self.evento | mudanca)
        self.origem.assert_not_called()
        self.assertEqual(list(self.pasta.iterdir()), [])

    def test_reserva_exclusiva_e_persistente(self):
        with mock.patch.object(evento_ler, "ler", return_value={"sha256": "a" * 64, "criterios": 1}) as ler:
            with ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(lambda _: evento_ler.consumir(self.pasta, self.evento), range(4)))
            evento_ler.consumir(self.pasta, self.evento)
            ler.assert_called_once()
        linhas = [json.loads(linha) for linha in self.arquivo.read_text().splitlines()]
        self.assertEqual([x["estado"] for x in linhas], ["reservado", "lido"])
        self.assertEqual(set(linhas[1]), {"estado", "evento", "numero", "criterios", "sha256"})
        self.assertEqual(self.arquivo.stat().st_mode & 0o777, 0o600)

    def test_leitura_so_consulta_a_issue_e_nao_guarda_seu_texto(self):
        issue = {
            "url": f"https://api.github.com/{ler_issue.ROTA}",
            "number": 476,
            "state": "open",
            "user": {"id": evento_ler.DONO},
            "labels": [{"id": evento_ler.ROTULO, "name": ler_issue.ETIQUETA}],
            "title": "Título interno",
            "body": "- [ ] Item interno",
        }
        self.origem.side_effect = [[self.evento], issue, [self.evento]]
        marco = {"numero": 476, "evento": evento_ler.ANTERIOR}
        (self.pasta / f"{evento_ler.ANTERIOR}.json").write_text(json.dumps(marco))
        evento_ler.rodada(self.pasta)
        chamadas = [mock.call("/events?per_page=100"), mock.call(""), mock.call("/events?per_page=100")]
        self.assertEqual(self.origem.call_args_list, chamadas)
        texto = self.arquivo.read_text()
        self.assertNotIn("interno", texto)
        self.assertEqual(json.loads(texto.splitlines()[-1])["criterios"], 1)

    def test_sem_leitura_se_o_numero_for_outro_ou_se_houver_pr(self):
        for alteracao in (
            {"number": 477},
            {"pull_request": {"url": "outra"}},
            {"state": "closed"},
            {"user": {"id": 1}},
        ):
            issue = {
                "url": f"https://api.github.com/{ler_issue.ROTA}",
                "number": 476,
                "state": "open",
                "user": {"id": evento_ler.DONO},
            }
            self.origem.side_effect = [issue | alteracao]
            with self.assertRaises(entrega.Recusa):
                evento_ler.ler(self.evento)

    def test_interrupcao_nao_permite_nova_leitura(self):
        with mock.patch.object(evento_ler, "ler", side_effect=entrega.Recusa) as ler:
            with self.assertRaises(entrega.Recusa):
                evento_ler.consumir(self.pasta, self.evento)
            evento_ler.consumir(self.pasta, self.evento)
            ler.assert_called_once()
        self.assertEqual(json.loads(self.arquivo.read_text())["estado"], "reservado")

    def test_falha_fechado_sem_marco(self):
        with self.assertRaises(OSError):
            evento_ler.rodada(self.pasta)
        self.origem.assert_not_called()
