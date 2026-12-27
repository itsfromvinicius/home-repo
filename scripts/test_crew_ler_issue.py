import contextlib
import os
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from scripts import crew_ler_issue


class Disparo(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.object(crew_ler_issue, "proxima", 0, create=True))

    def test_espera_da_rede_e_timeout_nao_seguram_a_rodada(self):
        entrou, soltar = threading.Event(), threading.Event()

        def pendente(*args, **kwargs):
            entrou.set()
            soltar.wait(3)
            raise crew_ler_issue.subprocess.TimeoutExpired("leitor", kwargs["timeout"])

        local = self.pasta / "_ler-476"
        local.mkdir(mode=0o700)
        (local / "40863462985.json").touch()
        with (
            mock.patch.object(crew_ler_issue, "crew", SimpleNamespace(STATE=self.pasta, ROOT=self.pasta)),
            mock.patch.dict(os.environ, {"CREW_CHIEF_AQUI": "1"}),
            mock.patch.object(crew_ler_issue.subprocess, "run", side_effect=pendente) as chamar,
        ):
            try:
                self.assertIsNone(crew_ler_issue.rodada())
                self.assertTrue(entrou.wait(2))
                self.assertTrue(crew_ler_issue.leitura.is_alive())
                self.assertIsNone(crew_ler_issue.rodada())
            finally:
                soltar.set()
            crew_ler_issue.leitura.join(timeout=3)
            self.assertIn("leitura", crew_ler_issue.rodada())
            self.assertIsNone(crew_ler_issue.rodada())
            chamar.assert_called_once()

    def test_nao_toca_links_nem_dispara_apos_fim(self):
        local = self.pasta / "_ler-476"
        local.mkdir(mode=0o700)
        externo = self.pasta / "externo"
        externo.touch(mode=0o600)
        os.utime(externo, (1, 1))
        marco = local / "40863462985.json"
        marco.symlink_to(externo)
        (local / "ultima").symlink_to(externo)
        with (
            mock.patch.object(crew_ler_issue, "crew", SimpleNamespace(STATE=self.pasta, ROOT=self.pasta)),
            mock.patch.dict(os.environ, {"CREW_CHIEF_AQUI": "1"}),
            mock.patch.object(crew_ler_issue.subprocess, "run") as chamar,
        ):
            crew_ler_issue.rodada()
            self.assertEqual(externo.stat().st_mtime, 1)
            marco.unlink()
            marco.touch(mode=0o600)
            (local / "fim.jsonl").touch(mode=0o600)
            crew_ler_issue.rodada()
            chamar.assert_not_called()

    def test_pasta_por_link_nao_inicia_consulta(self):
        destino = self.pasta / "externa"
        destino.mkdir(mode=0o700)
        (destino / "40863462985.json").touch(mode=0o600)
        (self.pasta / "_ler-476").symlink_to(destino, target_is_directory=True)
        with (
            mock.patch.object(crew_ler_issue, "crew", SimpleNamespace(STATE=self.pasta, ROOT=self.pasta)),
            mock.patch.dict(os.environ, {"CREW_CHIEF_AQUI": "1"}),
            mock.patch.object(crew_ler_issue.threading, "Thread") as iniciar,
        ):
            self.assertIsNone(crew_ler_issue.rodada())
            iniciar.assert_not_called()

    def test_apenas_chief_a_cada_cinco_minutos(self):
        local = self.pasta / "_ler-476"
        local.mkdir(mode=0o700)
        (local / "40863462985.json").touch(mode=0o600)
        with (
            mock.patch.object(crew_ler_issue, "crew", SimpleNamespace(STATE=self.pasta, ROOT=self.pasta)),
            mock.patch.dict(os.environ, {"CREW_CHIEF_AQUI": "0"}),
            mock.patch.object(crew_ler_issue.time, "monotonic", return_value=10) as agora,
            mock.patch.object(crew_ler_issue.subprocess, "run") as chamar,
        ):
            for valor in ("0", "2"):
                os.environ["CREW_CHIEF_AQUI"] = valor
                crew_ler_issue.rodada()
            chamar.assert_not_called()
            os.environ["CREW_CHIEF_AQUI"] = "1"
            crew_ler_issue.rodada()
            crew_ler_issue.leitura.join(timeout=3)
            self.assertTrue(crew_ler_issue.leitura.daemon)
            self.assertEqual(chamar.call_args.kwargs["timeout"], 15)
            self.assertIs(chamar.call_args.kwargs["check"], True)
            agora.return_value = 309
            crew_ler_issue.rodada()
            chamar.assert_called_once()
            agora.return_value = 310
            crew_ler_issue.rodada()
            crew_ler_issue.leitura.join(timeout=3)
            self.assertEqual(chamar.call_count, 2)

    def test_rodada_so_manda_o_caminho_e_nao_herda_permissoes(self):
        with contextlib.ExitStack() as pilha:
            pilha.enter_context(
                mock.patch.object(crew_ler_issue, "crew", SimpleNamespace(STATE=self.pasta, ROOT=self.pasta))
            )
            pilha.enter_context(mock.patch.dict(os.environ, {"CREW_CHIEF_AQUI": "1"}))
            iniciar = pilha.enter_context(mock.patch.object(crew_ler_issue.subprocess, "run"))
            crew_ler_issue.rodada()
            iniciar.assert_not_called()
            local = self.pasta / "_ler-476"
            local.mkdir(mode=0o700)
            (local / "40863462985.json").touch()
            crew_ler_issue.rodada()
            crew_ler_issue.rodada()
            crew_ler_issue.leitura.join(timeout=3)
            iniciar.assert_called_once()
            self.assertEqual(iniciar.call_args.kwargs["env"], {})
            self.assertEqual(iniciar.call_args.args[0][-2:], ["scripts.fabrica.evento_ler", str(local.resolve())])
