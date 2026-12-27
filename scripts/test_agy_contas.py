import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch

from scripts import agy_contas as agy

CASAS_DE_VERDADE = agy.CONTAS


class Contas(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pasta = Path(tmp.name)
        self.enterContext(patch.dict(os.environ, CREW_STATE_DIR=tmp.name, SSH_CONNECTION="herdada"))
        self.agora = self.enterContext(patch.object(agy.time, "time", return_value=1000))
        self.a, self.b = str(self.pasta / "a"), str(self.pasta / "b")
        self.enterContext(patch.object(agy, "CONTAS", (self.a, self.b)))

    def test_o_login_fica_fora_do_tmp_que_esvazia_ao_reiniciar(self):
        for casa in CASAS_DE_VERDADE:
            self.assertTrue(casa.startswith(os.path.expanduser("~/")), casa)

    def test_a_marca_e_uma_so_na_maquina_e_nao_uma_por_worktree(self):
        with patch.dict(os.environ, CREW_STATE_DIR=""):
            self.assertEqual(agy.marca(self.a).parent, Path.home() / ".local/share/crew/agy-cotas")

    def test_ambiente_de_cada_login(self):
        self.assertNotIn("SSH_CONNECTION", agy.ambiente(self.a))
        self.assertEqual(agy.ambiente(self.b)["SSH_CONNECTION"], "1")
        self.assertEqual(os.environ["SSH_CONNECTION"], "herdada")

    def chamadas(self, tentar):
        feitas = [c.args[0] for c in tentar.call_args_list]
        tentar.reset_mock()
        return feitas

    def test_conta_marcada_recebe_o_pedido_de_verdade_depois_do_intervalo(self):
        tentar = Mock(side_effect=[(3, "429 Resets in 58h18m39s"), (0, "")])
        self.assertEqual(agy.executar(tentar), 0)
        self.chamadas(tentar)
        tentar.side_effect = None
        tentar.return_value = (0, "")
        self.agora.return_value += agy.RETESTE_S - 1
        agy.executar(tentar)
        self.assertEqual(self.chamadas(tentar), [self.b])
        self.agora.return_value += 1
        agy.executar(tentar)
        agy.executar(tentar)
        self.assertEqual(self.chamadas(tentar), [self.a, self.b])
        self.assertTrue(agy.marca(self.a).exists())

    def test_reteste_ainda_sem_cota_espera_de_novo(self):
        tentar = Mock(side_effect=[(3, "429 Resets in 58h"), (0, ""), (3, "429 Resets in 57h"), (0, ""), (0, "")])
        agy.executar(tentar)
        self.agora.return_value += agy.RETESTE_S
        agy.executar(tentar)
        agy.executar(tentar)
        self.assertEqual(self.chamadas(tentar), [self.a, self.b, self.a, self.b, self.b])

    def test_reteste_com_outro_erro_passa_para_a_outra_conta(self):
        agy.registrar(self.a, 90000)
        self.agora.return_value += agy.RETESTE_S
        tentar = Mock(side_effect=[(7, "login expirado"), (0, ""), (0, "")])
        self.assertEqual(agy.executar(tentar), 0)
        agy.executar(tentar)
        self.assertEqual(self.chamadas(tentar), [self.a, self.b, self.b])
        self.assertTrue(agy.marca(self.a).exists())

    def test_com_as_duas_marcadas_ainda_tenta_e_informa_a_primeira_volta(self):
        tentar = Mock(side_effect=[(3, "RESOURCE_EXHAUSTED Resets in 2h"), (3, "429 Resets in 5m")] * 2)
        for _ in range(2):
            with self.assertRaisesRegex(agy.SemCota, "sem cota nas duas contas.*" + datetime.fromtimestamp(1300).strftime("%H:%M:%S")):
                agy.executar(tentar)
        self.assertEqual(self.chamadas(tentar), [self.a, self.b, self.a, self.b])

    def test_com_a_outra_sem_cota_tenta_a_marcada_antes_de_desistir(self):
        agy.registrar(self.a, 90000)
        tentar = Mock(side_effect=[(3, "429 Resets in 1h"), (0, "")])
        self.assertEqual(agy.executar(tentar), 0)
        self.assertEqual(self.chamadas(tentar), [self.b, self.a])

    def test_erro_comum_nao_troca(self):
        tentar = Mock(return_value=(7, "permissão negada"))
        self.assertEqual(agy.executar(tentar), 7)
        tentar.assert_called_once_with(self.a)

    def test_conta_fixa_nao_troca(self):
        tentar = Mock(return_value=(3, "429 Resets in 1h"))
        with self.assertRaises(agy.SemCota):
            agy.executar(tentar, self.b)
        tentar.assert_called_once_with(self.b)

    def test_sem_cota_na_ultima_tentativa_apaga_as_duas_saidas(self):
        arquivos = ("notas.json", "report.md")

        def tentar(casa, log):
            for nome in arquivos:
                (self.pasta / nome).write_text(casa)
            log.write('{"event":"result","result":{"status":"ERROR","error":"Individual quota reached. Resets in 1h"}}')
            return 3

        with self.assertRaises(agy.SemCota):
            agy.neon(self.pasta, tentar, arquivos=arquivos)
        for nome in arquivos:
            self.assertFalse((self.pasta / nome).exists())

    def test_neon_limpa_parciais_e_nao_confunde_sucesso_com_erro(self):
        def tentar(casa, log):
            for nome in ("report.md", "notas.json"):
                arquivo = self.pasta / nome
                self.assertFalse(arquivo.exists())
                arquivo.write_text(casa)
            if casa == self.a:
                log.write("AGY_ERROR: RESOURCE_EXHAUSTED Resets in 1h")
                return 3
            log.write("AGY_ERROR: 429 Resets in 3h\n")
            log.write('{"event":"result","result":{"status":"SUCCESS","response":"429"}}')
            return 0

        self.assertEqual(agy.neon(self.pasta, tentar, arquivos=("notas.json", "report.md")), 0)
        self.assertEqual((self.pasta / "notas.json").read_text(), self.b)
        self.assertNotIn("RESOURCE_EXHAUSTED", (self.pasta / "rodada.jsonl").read_text())
