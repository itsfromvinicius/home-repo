import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from scripts.fabrica import entrega, evento_ler, ler_issue


class Entrada(unittest.TestCase):
    def setUp(self):
        self.https = self.enterContext(mock.patch.object(evento_ler.http.client, "HTTPSConnection"))
        self.conexao = self.https.return_value
        self.resposta = self.conexao.getresponse.return_value
        self.resposta.status = 200
        self.resposta.getheader.return_value = ""

    def test_api_publica_sem_autorizacao_nem_redirecionamento(self):
        self.resposta.read.return_value = b"[]" + b" " * 1_999_998
        self.assertEqual(evento_ler.consultar("/events?per_page=100"), [])
        self.https.assert_called_once_with("api.github.com", timeout=3)
        self.conexao.request.assert_called_once_with(
            "GET",
            "/repos/itsfromvinicius/home-repo/issues/476/events?per_page=100",
            headers={"User-Agent": "home-repo-leitura"},
        )
        self.resposta.read.assert_called_once_with(2_000_001)
        self.conexao.close.assert_called_once()
        self.resposta.read.return_value += b" "
        with self.assertRaises(entrega.Recusa):
            evento_ler.consultar("")

    def test_resposta_curta_valida(self):
        self.resposta.read.return_value = b"[]"
        self.assertEqual(evento_ler.consultar(""), [])

    def test_nao_le_erro_ou_historico_truncado(self):
        for status, link in ((199, ""), (201, ""), (302, ""), (403, ""), (200, '<outra>; rel="next"')):
            self.resposta.status = status
            self.resposta.getheader.return_value = link
            with self.subTest(status=status), self.assertRaises(entrega.Recusa):
                evento_ler.consultar("")
        self.resposta.read.assert_not_called()
        self.assertEqual(self.conexao.close.call_count, 5)

    def test_sem_id_correto_ou_apos_limite_em_bytes(self):
        for dados in (None, {}, {"evento": 6}, {"evento": 8}):
            with self.assertRaises(entrega.Recusa):
                ler_issue.preparar(dados, 7)
        dados = {"evento": 7, "titulo": "ç"}
        texto = ler_issue.preparar(dados, 7)
        self.assertIn("ç", texto)
        self.assertEqual(texto, json.dumps(json.loads(texto), ensure_ascii=False, sort_keys=True))
        dados["titulo"] += "a" * (100_000 - len(texto.encode()))
        self.assertEqual(len(ler_issue.preparar(dados, 7).encode()), 100_000)
        dados["titulo"] += "a"
        with self.assertRaises(entrega.Recusa):
            ler_issue.preparar(dados, 7)


class Recibo(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.numero = evento_ler.ANTERIOR + 1
        self.evento = {
            "id": self.numero,
            "created_at": "2026-01-01T00:00:02Z",
            "event": "labeled",
            "actor": {"id": evento_ler.DONO},
            "label": {"name": ler_issue.ETIQUETA},
        }
        self.arquivo = self.pasta / "fim.jsonl"
        self.marco = self.pasta / f"{evento_ler.ANTERIOR}.json"
        self.inicio = 1767225600
        self.agora = self.enterContext(mock.patch("time.time", return_value=self.inicio + 5))
        self.origem = self.enterContext(mock.patch.object(evento_ler, "consultar", side_effect=AssertionError))

    def test_antigo_retirado_outro_ator_ou_etiqueta_nao_disparam(self):
        for mudanca in (
            {"id": evento_ler.ANTERIOR},
            {"event": "unlabeled"},
            {"actor": {"id": 1}},
            {"label": {"name": "agent:implement"}},
        ):
            evento_ler.consumir(self.pasta, self.evento | mudanca, self.inicio + 900)
        self.origem.assert_not_called()
        self.assertEqual(list(self.pasta.iterdir()), [])

    def test_reserva_exclusiva_e_persistente(self):
        with mock.patch.object(evento_ler, "ler", return_value={"sha256": "a" * 64, "criterios": 1}) as ler:
            with ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(lambda _: evento_ler.consumir(self.pasta, self.evento, self.inicio + 900), range(4)))
            evento_ler.consumir(self.pasta, self.evento, self.inicio + 900)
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
            "labels": [{"id": 13647591224, "name": "agent:ler"}],
            "title": "Título interno",
            "body": "- [ ] Item interno",
        }
        self.origem.side_effect = [[self.evento], issue, [self.evento]]
        self.habilitar()
        evento_ler.rodada(self.pasta)
        self.agora.return_value += 300
        for _ in range(12):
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
                evento_ler.ler(self.evento, self.inicio + 900)

    def test_interrupcao_nao_permite_nova_leitura(self):
        with mock.patch.object(evento_ler, "ler", side_effect=entrega.Recusa) as ler:
            with self.assertRaises(entrega.Recusa):
                evento_ler.consumir(self.pasta, self.evento, self.inicio + 900)
            evento_ler.consumir(self.pasta, self.evento, self.inicio + 900)
            ler.assert_called_once()
        self.assertEqual(json.loads(self.arquivo.read_text())["estado"], "reservado")

    def habilitar(self):
        dados = {"numero": 476, "evento": evento_ler.ANTERIOR, "inicio": self.inicio, "fim": self.inicio + 900}
        self.marco.write_text(json.dumps(dados))
        self.marco.chmod(0o600)

    def test_prazo_encerrado_nao_reabre_nem_se_o_relogio_voltar(self):
        self.habilitar()
        self.agora.return_value = self.inicio + 900
        evento_ler.rodada(self.pasta)
        self.agora.return_value -= 100
        evento_ler.rodada(self.pasta)
        self.origem.assert_not_called()
        self.assertEqual(json.loads(self.arquivo.read_text())["estado"], "expirado")

    def test_se_expirar_durante_a_consulta_dos_eventos_nao_baixa_a_issue(self):
        self.habilitar()
        self.agora.return_value = self.inicio - 1
        evento_ler.rodada(self.pasta)
        self.origem.assert_not_called()
        self.agora.return_value = self.inicio

        def expirar(_):
            self.agora.return_value = self.inicio + 900
            return [self.evento]

        self.origem.side_effect = expirar
        evento_ler.rodada(self.pasta)
        evento_ler.rodada(self.pasta)
        self.origem.assert_called_once_with("/events?per_page=100")
        self.assertEqual(json.loads(self.arquivo.read_text())["estado"], "expirado")

    def test_evento_anterior_a_janela_nao_pede_corpo(self):
        self.habilitar()
        self.origem.side_effect = [[self.evento | {"created_at": "2025-12-31T23:59:59Z"}]]
        evento_ler.rodada(self.pasta)
        self.origem.assert_called_once_with("/events?per_page=100")
        self.assertFalse(self.arquivo.exists())

    def test_marco_externo_nao_habilita(self):
        self.habilitar()
        externo = self.marco.rename(self.pasta / "externo")
        self.marco.symlink_to(externo)
        with self.assertRaises((OSError, entrega.Recusa)):
            evento_ler.rodada(self.pasta)
        self.origem.assert_not_called()

    def test_autorizacao_do_marco_e_permissoes_exatas(self):
        self.habilitar()
        dados = json.loads(self.marco.read_text())
        self.assertEqual(dados["evento"], 40863462985)
        for alteracao in (
            {"evento": 1},
            {"evento": 40863462986},
            {"numero": 475},
            {"numero": 477},
            {"inicio": 0},
            {"inicio": 1.5},
            {"fim": self.inicio},
            {"fim": self.inicio - 1},
            {"fim": "123"},
        ):
            self.marco.write_text(json.dumps(dados | alteracao))
            with self.subTest(alteracao=alteracao), self.assertRaises(entrega.Recusa):
                evento_ler.rodada(self.pasta)
        self.habilitar()
        self.pasta.chmod(0o755)
        with self.assertRaises(entrega.Recusa):
            evento_ler.rodada(self.pasta)
        self.pasta.chmod(0o700)
        self.marco.chmod(0o644)
        with self.assertRaises(entrega.Recusa):
            evento_ler.rodada(self.pasta)
        self.marco.chmod(0o600)
        (self.pasta / "alias").hardlink_to(self.marco)
        with self.assertRaises(entrega.Recusa):
            evento_ler.rodada(self.pasta)
        self.origem.assert_not_called()

    def test_ultima_transicao_e_limite_do_prazo(self):
        self.habilitar()
        retirada = self.evento | {"event": "unlabeled"}
        outra = self.evento | {"label": {"name": "outra"}}
        self.origem.side_effect = [
            [],
            [self.evento, retirada, outra],
            [self.evento | {"created_at": "2026-01-01T00:15:00Z"}],
        ]
        for _ in range(3):
            evento_ler.rodada(self.pasta)
        self.assertFalse(self.arquivo.exists())
        with self.assertRaises(entrega.Recusa):
            evento_ler.pedir("", self.agora.return_value)
        self.assertEqual(self.origem.call_count, 3)

    def test_identidade_exata_e_sem_outros_agentes(self):
        self.assertTrue(evento_ler.elegivel(self.evento | {"actor": {"id": 48294278}}))
        for troca in ({"id": True}, {"id": 1}, {"actor": {"id": 48294279}}, {"actor": {"id": 48294277}}):
            self.assertFalse(evento_ler.elegivel(self.evento | troca))
        issue = {
            "url": f"https://api.github.com/{ler_issue.ROTA}",
            "number": 476,
            "state": "open",
            "user": {"id": 48294278},
        }
        certa = {"id": 13647591224, "name": "agent:ler"}
        for troca in (
            {"url": "outra"},
            {"labels": []},
            {"labels": [certa, {"id": 44, "name": "agent:review"}]},
            {"labels": [certa | {"id": 2}]},
            {"user": {"id": 48294279}},
            {"number": 475},
        ):
            self.origem.side_effect = [issue | troca]
            with self.subTest(troca=troca), self.assertRaises(entrega.Recusa):
                evento_ler.ler(self.evento, self.inicio + 900)

    def test_cli_de_marco_invalido_termina_sem_consultar(self):
        import runpy
        import sys
        import warnings

        with warnings.catch_warnings(), mock.patch.object(sys, "argv", ["leitor", str(self.pasta)]):
            warnings.simplefilter("ignore", RuntimeWarning)
            with self.assertRaises(SystemExit) as saida:
                runpy.run_module("scripts.fabrica.evento_ler", run_name="__main__")
            self.assertEqual(saida.exception.code, 1)

    def test_marco_de_outro_usuario_e_permissoes_menores(self):
        self.habilitar()
        info = self.marco.stat()
        for uid in (info.st_uid - 1, info.st_uid + 1):
            with mock.patch.object(evento_ler.os, "getuid", return_value=uid), self.assertRaises(entrega.Recusa):
                evento_ler.janela(self.pasta)
            falso = mock.Mock(st_uid=uid, st_mode=info.st_mode, st_nlink=1)
            with mock.patch.object(evento_ler.os, "fstat", return_value=falso), self.assertRaises(entrega.Recusa):
                evento_ler.janela(self.pasta)
        self.pasta.chmod(0o500)
        try:
            with self.assertRaises(entrega.Recusa):
                evento_ler.janela(self.pasta)
        finally:
            self.pasta.chmod(0o700)
        self.marco.chmod(0o400)
        with self.assertRaises(entrega.Recusa):
            evento_ler.janela(self.pasta)

    def test_primeiro_segundo_inclusivo_e_ultimo_exclusivo(self):
        self.habilitar()
        self.origem.side_effect = [
            [self.evento | {"created_at": "2026-01-01T00:15:01Z"}],
            [self.evento | {"created_at": "2026-01-01T00:00:00Z"}],
        ]
        with mock.patch.object(evento_ler, "ler", return_value={}) as ler:
            evento_ler.rodada(self.pasta)
            ler.assert_not_called()
            evento_ler.rodada(self.pasta)
            ler.assert_called_once()

    def test_prazo_ja_vencido_antes_e_durante_a_busca(self):
        self.habilitar()
        fim = self.inicio + 900
        self.agora.return_value = fim + 1
        with self.assertRaises(entrega.Recusa):
            evento_ler.pedir("", fim)
        evento_ler.rodada(self.pasta)
        self.origem.assert_not_called()
        self.assertEqual(json.loads(self.arquivo.read_text())["estado"], "expirado")

    def test_resposta_tardia_com_evento_valido_nao_reserva(self):
        self.habilitar()

        def tardia(_):
            self.agora.return_value = self.inicio + 901
            return [self.evento]

        self.origem.side_effect = tardia
        evento_ler.rodada(self.pasta)
        self.origem.assert_called_once_with("/events?per_page=100")
        self.assertEqual(json.loads(self.arquivo.read_text())["estado"], "expirado")

    def test_rotulo_e_transicao_exatos(self):
        for nome in ("agent:implementar", "agent:ler-mais"):
            outro = self.evento | {"label": {"name": nome}}
            self.origem.side_effect = [[self.evento, outro]]
            self.assertEqual(evento_ler.ultimo(self.inicio + 900), self.evento)
            self.assertFalse(evento_ler.elegivel(outro))
        self.assertFalse(evento_ler.elegivel(self.evento | {"event": "closed"}))
        self.origem.side_effect = [{"url": "https://api.github.com/aaa", "number": 476}]
        with self.assertRaises(entrega.Recusa):
            evento_ler.ler(self.evento, self.inicio + 900)

    def test_diretorio_aberto_com_protecao_e_sincronizado(self):
        import os

        with (
            mock.patch.object(os, "open", wraps=os.open) as abrir,
            mock.patch.object(os, "fsync", wraps=os.fsync) as sincronizar,
            mock.patch.object(evento_ler, "ler", return_value={}),
        ):
            evento_ler.consumir(self.pasta, self.evento, self.inicio + 900)
        abrir.assert_any_call(self.pasta, os.O_RDONLY | os.O_DIRECTORY)
        self.assertEqual(sincronizar.call_count, 3)

    def test_pasta_e_arquivo_exigem_dono_e_vinculo(self):
        self.habilitar()
        info = self.pasta.stat()
        for uid in (info.st_uid - 1, info.st_uid + 1):
            falso = mock.Mock(st_uid=uid, st_mode=info.st_mode)
            with mock.patch.object(Path, "lstat", return_value=falso), self.assertRaises(entrega.Recusa):
                evento_ler.janela(self.pasta)
        marco = self.marco.stat()
        removido = mock.Mock(st_uid=marco.st_uid, st_mode=marco.st_mode, st_nlink=0)
        with mock.patch.object(evento_ler.os, "fstat", return_value=removido), self.assertRaises(entrega.Recusa):
            evento_ler.janela(self.pasta)

    def test_janela_exige_inicio_positivo(self):
        self.habilitar()
        dados = json.loads(self.marco.read_text())
        self.marco.write_text(json.dumps(dados | {"inicio": -1}))
        with self.assertRaises(entrega.Recusa):
            evento_ler.janela(self.pasta)
        self.marco.write_text(json.dumps(dados | {"inicio": 1}))
        self.assertEqual(evento_ler.janela(self.pasta), (1, self.inicio + 900))

    def test_falha_fechado_sem_marco(self):
        with self.assertRaises(OSError):
            evento_ler.rodada(self.pasta)
        self.origem.assert_not_called()
