import contextlib
import io
import os
import sys
import threading
import time
import types
from unittest import mock

from scripts.test_crew import CHIEF
from scripts.test_crew_fila_sem_painel import FilaQueCai

NOVO = "w1:pB"


class Processo:
    pid = 4242

    def __init__(self, codigo=None):
        self.codigo = codigo

    def poll(self):
        return self.codigo


class RitmoDaFila(FilaQueCai):
    def setUp(self):
        super().setUp()
        self.modulo = self.crew.module("crew_fila_ritmo")
        self.leituras, self.abertos_agora, self.mortos = [], [], []
        self.crew.module("crew_recursos").refresh = lambda: self.leituras.append(1)
        self.crew.module("crew_coracao").matar = self.mortos.append
        self.modulo.subprocess = types.SimpleNamespace(Popen=self.abrir, DEVNULL=-3, STDOUT=-2)
        self.processo = Processo()
        self.coracao = types.SimpleNamespace(chief=CHIEF)
        self.ritmo = self.modulo.Ritmo(self.coracao)

    def abrir(self, comando, **opcoes):
        self.abertos_agora.append((comando, opcoes))
        return self.processo

    def passo(self):
        with contextlib.redirect_stdout(io.StringIO()) as saida:
            self.ritmo.passo()
        return saida.getvalue()

    def test_com_tarefa_na_fila_anda_em_processo_proprio_no_painel_do_chief(self):
        self.encher("um")
        self.coracao.chief = NOVO
        self.passo()
        ((comando, opcoes),) = self.abertos_agora
        self.assertEqual(comando[0], sys.executable)
        self.assertEqual(comando[-2:], ["fila", "--andar"])
        self.assertEqual(opcoes["env"]["HERDR_PANE_ID"], NOVO)

    def test_fila_vazia_so_le_os_recursos(self):
        self.passo()
        self.assertEqual((len(self.leituras), self.abertos_agora), (1, []))

    def test_nao_abre_outra_rodada_com_uma_em_andamento(self):
        self.encher("um")
        self.passo()
        self.passo()
        self.assertEqual((len(self.leituras), len(self.abertos_agora)), (2, 1))
        self.processo.codigo = 0
        self.passo()
        self.assertEqual(len(self.abertos_agora), 2)

    def test_rodada_que_falha_deixa_a_causa_no_log_do_vigia(self):
        self.encher("um")
        self.passo()
        self.processo.codigo = 1
        with open(self.modulo.registro(), "w", encoding="utf-8") as f:
            f.write("trancada")
        self.assertIn("rodada da Fila falhou: trancada", self.passo())

    def test_rodada_presa_e_derrubada_e_avisada(self):
        self.encher("um")
        self.passo()
        self.clock.now += self.modulo.LIMITE_SEGUNDOS
        self.passo()
        self.assertEqual(self.mortos, [])
        self.clock.now += 1
        self.passo()
        self.assertEqual((self.mortos, self.quantos("fila_falha")), ([Processo.pid], 1))

    def test_rodada_do_vigia_presa_nao_para_a_fila(self):
        self.encher("um")
        self.modulo.PASSO_SEGUNDOS = 0.02
        andou = threading.Event()
        self.modulo.subprocess.Popen = lambda *a, **k: andou.set() or self.processo
        args = types.SimpleNamespace(chief=CHIEF, rounds=0)
        with mock.patch.object(self.crew, "watch_loop", lambda a, bater, calar: andou.wait(5)):
            self.assertTrue(self.crew.module("crew_coracao").vigiar(args))

    def test_erro_num_passo_nao_mata_o_ritmo(self):
        self.modulo.PASSO_SEGUNDOS = 0.02
        voltas, segunda = [], threading.Event()

        def passo():
            voltas.append(1)
            if len(voltas) > 1:
                segunda.set()
            raise OSError("sem processo")

        self.ritmo.passo = passo
        with contextlib.redirect_stdout(io.StringIO()) as saida, self.ritmo:
            self.assertTrue(segunda.wait(5))
        self.assertIn("sem processo", saida.getvalue())

    def test_ao_sair_o_ritmo_para(self):
        self.modulo.PASSO_SEGUNDOS = 0.02
        with self.ritmo:
            pass
        antes = len(self.leituras)
        time.sleep(0.1)
        self.assertEqual(len(self.leituras), antes)

    def test_rodada_contada_e_maquina_que_empurra_nao_tem_ritmo(self):
        coracao = self.crew.module("crew_coracao")
        self.assertIsInstance(coracao.ritmo(self.coracao, types.SimpleNamespace(rounds=0)), self.modulo.Ritmo)
        self.assertNotIsInstance(coracao.ritmo(self.coracao, types.SimpleNamespace(rounds=1)), self.modulo.Ritmo)
        with mock.patch.dict(os.environ, CREW_CHIEF_EM="vps"):
            self.assertNotIsInstance(coracao.ritmo(self.coracao, types.SimpleNamespace(rounds=0)), self.modulo.Ritmo)
