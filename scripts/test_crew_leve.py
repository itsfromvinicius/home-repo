import argparse
import contextlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts import crew

ALVO = "scripts.test_crew_log.CustoTest.test_astra_e_sonnet"


class Unitarios(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.estado = Path(pasta.name)
        (self.estado / "leve-v1.ok").touch()
        self.leve = crew.module("crew_leve")
        self.pesado = crew.module("crew_pesado")
        self.livre, self.ocupada = 2304, []
        self.enterContext(mock.patch.object(crew, "STATE", pasta.name))
        self.enterContext(mock.patch.dict(os.environ, CREW_STATE_DIR=pasta.name, CREW_PESADO_ID=""))
        self.enterContext(mock.patch.object(self.pesado, "memoria_livre_gib", lambda: self.livre / 1024))
        self.enterContext(mock.patch.object(crew.module("crew_coletas"), "em_andamento", lambda: self.ocupada))

    def pesadas(self, quantas):
        for n in range(quantas):
            self.pesado.gravar(dict(id=str(n), pid=os.getpid(), em=n, prioridade="normal", estado="espera"))

    def test_migracao_exige_liberacao_e_espera_a_antiga_sair_sozinha(self):
        (self.estado / "leve-v1.ok").unlink()
        with self.assertRaisesRegex(crew.Fail, "desligada"):
            self.leve.conferir_migracao()
        (self.estado / "leve-v1.ok").write_text("ativo")
        os.makedirs(self.pesado.pasta(), exist_ok=True)
        self.pesadas(1)
        with self.assertRaisesRegex(crew.Fail, "antiga"):
            self.leve.conferir_migracao()
        (antiga,) = self.pesado.fichas()
        self.assertEqual(antiga["estado"], "espera")
        antiga["aceita_leve"] = True
        self.pesado.gravar(antiga)
        self.leve.conferir_migracao()

    def test_sonda_antiga_ve_uma_espera_na_frente_mesmo_se_for_do_dono(self):
        leve = self.leve.entrar(ALVO)
        self.pesadas(1)
        antiga = next(f for f in self.pesado.fichas() if f["id"] == "0")
        antiga.update(prioridade="dono", em=1)
        self.pesado.gravar(antiga)
        self.assertTrue(self.leve.reservar(leve))
        self.livre = 5120

        def primeira():
            fila = (x for x in self.pesado.fichas() if x["estado"] == "espera")
            return min(fila, key=self.pesado.ordem)["id"]

        self.assertNotEqual(primeira(), antiga["id"])
        self.leve.sair(leve)
        self.assertEqual(primeira(), antiga["id"])
        self.assertTrue(self.pesado.minha_vez(antiga, 2, 5))

    def test_com_13_pesadas_esperando_e_zero_rodando_so_uma_leve_por_vez(self):
        os.makedirs(self.pesado.pasta())
        self.pesadas(13)
        primeira = self.leve.entrar(ALVO)
        segunda = self.leve.entrar("scripts.test_crew_pronto")
        self.assertFalse(self.leve.reservar(segunda))
        self.assertTrue(self.leve.reservar(primeira))
        self.livre = 5120
        self.assertFalse(self.pesado.minha_vez(dict(id="0"), 2, 5))
        self.livre = 2304
        self.assertFalse(self.leve.reservar(segunda))
        self.leve.sair(primeira)
        self.livre = 2303
        self.assertFalse(self.leve.reservar(segunda))
        self.livre = 2304
        self.assertTrue(self.leve.reservar(segunda))
        self.leve.sair(segunda)
        self.assertEqual(len(self.pesado.fichas()), 13)
        proxima = next(f for f in self.pesado.fichas() if f["id"] == "0")
        self.assertFalse(self.pesado.minha_vez(proxima, 2, 5))
        self.livre = 5120
        self.assertTrue(self.pesado.minha_vez(proxima, 2, 5))

    def test_13_leves_de_worktrees_diferentes_passam_em_ordem_sem_repetir(self):
        pedidos = []
        for n in range(13):
            with mock.patch.object(os, "getcwd", return_value=f"/worktree/{n}"):
                pedidos.append(self.leve.entrar(ALVO))
        for pedido in pedidos:
            self.assertTrue(self.leve.reservar(pedido))
            self.assertFalse(self.leve.reservar(pedido))
            self.leve.sair(pedido)
        self.assertEqual(self.pesado.fichas(), [])

    def test_mesma_prova_na_mesma_pasta_nao_duplica(self):
        pedido = self.leve.entrar(ALVO)
        with self.assertRaises(crew.Fail):
            self.leve.entrar(ALVO)
        self.assertTrue(self.leve.reservar(pedido))
        with self.assertRaises(crew.Fail):
            self.leve.entrar(ALVO)

    def test_coleta_posts_e_pesada_com_memoria_tem_vez_antes_da_leve(self):
        pedido = self.leve.entrar(ALVO)
        for ocupacao in ("radar.service", "x-sai-teste.service", "Chrome do robô"):
            self.ocupada = [ocupacao]
            self.assertFalse(self.leve.reservar(pedido))
        self.ocupada = []
        self.livre = 5120
        self.pesadas(1)
        self.assertFalse(self.leve.reservar(pedido))
        self.livre -= 1
        self.assertTrue(self.leve.reservar(pedido))

    def test_so_aceita_um_alvo_unitario_conhecido(self):
        for alvo in ("scripts.test_crew_log", "scripts.test_crew_log.CustoTest", ALVO):
            self.leve.validar(alvo)
        for alvo in (
            "",
            "discover",
            "scripts.mutar",
            "scripts.freios.partes",
            "scripts.posts_x.test_site",
            "scripts.test_crew",
            "scripts.test_crew_log_falso",
            "scripts.test_crew_log;id",
            ALVO + ".outro",
        ):
            with self.subTest(alvo=alvo), self.assertRaises(crew.Fail):
                self.leve.validar(alvo)

    def test_comando_so_entrega_o_alvo_sem_shell_com_limites(self):
        parser = argparse.ArgumentParser()
        self.pesado.registrar(parser.add_subparsers())
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            parser.parse_args(["leve", ALVO, "--", "sh"])
        args = parser.parse_args(["leve", ALVO])
        self.enterContext(mock.patch.object(crew, "run", return_value="/clone/.git"))
        with mock.patch.object(self.leve, "rodar", return_value=0) as rodar, self.assertRaises(SystemExit) as saiu:
            args.fn(args)
        rodar.assert_called_once_with(ALVO)
        self.assertEqual(saiu.exception.code, 0)
        comando = self.leve.envolver(ALVO, str(self.estado))
        self.assertEqual(comando[:2], ["systemd-run", "--user"])
        for limite in (
            "CPUQuota=50%",
            "MemoryMax=256M",
            "MemorySwapMax=0",
            "RuntimeMaxSec=45s",
            "KillMode=control-group",
            "TasksMax=1",
            "SystemCallFilter=~@network-io",
            "--wait",
            "--pipe",
            "--collect",
            "--same-dir",
        ):
            self.assertIn(limite, comando)
        self.assertEqual(comando[-4:], ["-m", "unittest", "-f", ALVO])

    def test_nao_espera_a_si_mesma_dentro_de_pesado(self):
        with mock.patch.dict(os.environ, CREW_PESADO_ID="outra"), self.assertRaisesRegex(crew.Fail, "dentro"):
            self.leve.comando(argparse.Namespace(alvo=ALVO))

    def test_outra_pasta_com_arquivo_homonimo_nao_passa(self):
        with mock.patch.object(crew, "run", side_effect=["/um/.git", "/outro/.git"]), self.assertRaises(crew.Fail):
            self.leve.comando(argparse.Namespace(alvo=ALVO))
        self.assertEqual(self.pesado.fichas(), [])

    def test_nao_cria_fila_propria_na_worktree(self):
        (self.estado / ".git").touch()
        with mock.patch.object(crew, "ROOT", str(self.estado)), mock.patch.dict(os.environ, CREW_STATE_DIR=""):
            with self.assertRaises(crew.Fail):
                self.leve.comando(argparse.Namespace(alvo=ALVO))

    def test_estouro_nao_repete_nem_perde_o_pedido_e_libera_a_vaga(self):
        for saida_do_filho, rc in ((124, 124), (-9, 137), (1, 1), (0, 0)):
            saida = io.StringIO()
            with mock.patch.object(subprocess, "Popen") as executar, contextlib.redirect_stderr(saida):
                filho = executar.return_value.__enter__.return_value
                filho.pid, filho.wait.return_value = os.getpid(), saida_do_filho
                self.assertEqual(self.leve.rodar(ALVO), rc)
            executar.assert_called_once()
            self.assertEqual(self.pesado.fichas(), [])
            ultima = json.loads((self.estado / "_log/leve.jsonl").read_text().splitlines()[-1])
            self.assertEqual((ultima["alvo"], ultima["pasta"], ultima["rc"]), (ALVO, os.getcwd(), rc))
            self.assertLess(ultima["espera_s"], 30)
            self.assertLess(ultima["duracao_s"], 30)
            self.assertEqual("pesado" in saida.getvalue(), bool(rc))

    def test_sem_systemd_nao_tenta_rodar_solto(self):
        self.enterContext(contextlib.redirect_stderr(io.StringIO()))
        with (
            mock.patch.object(subprocess, "Popen", side_effect=FileNotFoundError) as executar,
            self.assertRaises(crew.Fail),
        ):
            self.leve.rodar(ALVO)
        executar.assert_called_once()
        self.assertEqual(self.pesado.fichas(), [])
