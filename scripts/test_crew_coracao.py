import contextlib
import datetime
import json
import os
import subprocess
import sys
import time
import types
import unittest
from unittest.mock import patch

from scripts.test_crew import CrewCase

PID_VIVO = 4242
VIGIA = "C:\\Python\\python.exe %USERPROFILE%\\home-repo\\scripts\\crew.py watch --chief w3:p3 --every 20 --stall 20"


class Coracao(CrewCase):
    def setUp(self):
        super().setUp()
        self.coracao = self.crew.module("crew_coracao")
        self.coracao.PULSO_SEGUNDOS = 0.05

    def batida(self):
        with open(self.crew.HEARTBEAT, encoding="utf-8") as f:
            return json.load(f)

    def envelhecer(self):
        velho = time.time() - 3600
        os.utime(self.crew.HEARTBEAT, (velho, velho))
        return velho

    def esperar_batida_nova(self, velho):
        limite = time.time() + 5
        while os.path.getmtime(self.crew.HEARTBEAT) <= velho + 1:
            self.assertLess(time.time(), limite, "the thread did not beat")
            time.sleep(0.02)

    def test_a_thread_bate_enquanto_a_volta_demora(self):
        with self.coracao.Coracao("w3:p3") as coracao:
            coracao.bater("w3:p3")
            self.esperar_batida_nova(self.envelhecer())
            batida = self.batida()
        self.assertEqual(batida["pid"], os.getpid())
        self.assertEqual(batida["chief"], "w3:p3")
        self.assertEqual(batida["volta"], self.coracao.instante(coracao.volta))

    def test_quem_ja_abriu_a_batida_nunca_ve_a_escrita_pela_metade(self):
        coracao = self.coracao.Coracao("w3:p3")
        coracao.bater("w3:p3")
        with open(self.crew.HEARTBEAT, encoding="utf-8") as aberta:
            coracao.bater("w9:p9")
            self.assertEqual(json.load(aberta)["chief"], "w3:p3")
        self.assertEqual(self.batida()["chief"], "w9:p9")
        self.assertEqual([n for n in os.listdir(self.state) if n.endswith(".tmp")], [])

    def test_uma_batida_barrada_pelo_leitor_nao_mata_a_thread(self):
        escrever, barradas = self.crew.write_text, []

        def barrar(*args):
            barradas.append(args)
            self.crew.write_text = escrever
            raise PermissionError("em uso")

        with self.coracao.Coracao("w3:p3") as coracao:
            coracao.bater("w3:p3")
            velho = self.envelhecer()
            self.crew.write_text = barrar
            limite = time.time() + 5
            while not barradas and time.time() < limite:
                time.sleep(0.02)
            self.assertEqual(len(barradas), 1)
            self.envelhecer()
            self.esperar_batida_nova(velho)

    def test_com_a_volta_travada_a_thread_para_de_bater(self):
        with self.coracao.Coracao("w3:p3") as coracao:
            coracao.bater("w3:p3")
            with coracao.trava:
                coracao.volta -= self.coracao.TRAVADO_MINUTOS * 60 + 1
                velho = self.envelhecer()
            time.sleep(0.3)
            self.assertEqual(os.path.getmtime(self.crew.HEARTBEAT), velho)

    def test_ao_sair_o_vigia_cala_e_a_thread_nao_recria_a_batida(self):
        with self.coracao.Coracao("w3:p3") as coracao:
            coracao.bater("w3:p3")
            coracao.calar()
            time.sleep(0.2)
        self.assertFalse(os.path.exists(self.crew.HEARTBEAT))

    def test_vigia_que_cai_antes_da_primeira_volta_nao_deixa_batida(self):
        with self.coracao.Coracao("w3:p3"):
            time.sleep(0.3)
        self.assertFalse(os.path.exists(self.crew.HEARTBEAT))

    def test_o_laco_do_vigia_sai_sem_deixar_a_thread_viva(self):
        self.watch()
        self.assertTrue(os.path.exists(self.crew.HEARTBEAT))
        os.remove(self.crew.HEARTBEAT)
        time.sleep(0.2)
        self.assertFalse(os.path.exists(self.crew.HEARTBEAT))


class GuardaComPidVivo(CrewCase):
    def setUp(self):
        super().setUp()
        self.add_worker()
        self.crew.watcher_alive = lambda: False
        self.religados, self.mortos = [], []
        self.crew.start_watcher = self.religar
        self.coracao = self.crew.module("crew_coracao")
        self.linha = VIGIA
        self.coracao.linha_de_comando = lambda pid: self.linha if pid == PID_VIVO else ""
        self.coracao.matar = self.matar
        self.trava_do_vigia = None
        self.agora = datetime.datetime.now().astimezone()

    def religar(self, chief):
        self.religados.append(chief)
        self.crew.watcher_alive = lambda: True
        return 0

    def matar(self, pid):
        self.mortos.append(pid)
        if self.trava_do_vigia:
            self.trava_do_vigia.close()

    def prender_a_trava(self):
        self.trava_do_vigia = open(os.path.join(self.state, "watch.lock"), "a+b")
        self.addCleanup(self.trava_do_vigia.close)
        self.assertTrue(self.crew.module("crew_fila").tentar_travar(self.trava_do_vigia))

    def bater(self, minutos_atras, volta=True):
        marca = (self.agora - datetime.timedelta(minutes=minutos_atras)).isoformat(timespec="seconds")
        batida = dict(at=marca, pid=PID_VIVO, chief="w3:p3", **(dict(volta=marca) if volta else {}))
        os.makedirs(self.state, exist_ok=True)
        with open(self.crew.HEARTBEAT, "w", encoding="utf-8") as f:
            json.dump(batida, f)

    def guardar(self):
        return self.coracao.guardar(15, agora=self.agora)

    def log(self):
        caminho = os.path.join(self.state, "watch.log")
        if not os.path.exists(caminho):
            return []
        with open(caminho, encoding="utf-8") as f:
            return [json.loads(linha) for linha in f]

    def travado(self):
        self.bater(self.coracao.TRAVADO_MINUTOS + 5)
        self.prender_a_trava()

    def test_vigia_vivo_com_volta_recente_espera_em_vez_de_religar(self):
        self.bater(2)
        resposta = self.guardar()
        self.assertTrue(resposta["ok"])
        self.assertFalse(resposta["revived"])
        self.assertIn("waiting", resposta["note"])
        self.assertEqual(self.religados, [])

    def test_batida_antiga_sem_volta_usa_a_hora_da_batida(self):
        self.bater(2, volta=False)
        self.assertFalse(self.guardar()["revived"])
        self.assertEqual(self.religados, [])

    def test_vigia_travado_e_morto_a_trava_solta_e_outro_sobe(self):
        self.travado()
        resposta = self.guardar()
        self.assertEqual(self.mortos, [PID_VIVO])
        self.assertEqual(self.religados, ["w3:p3"])
        self.assertEqual(resposta, dict(ok=True, revived=True, killed_stuck=PID_VIVO))
        self.assertEqual(
            [(e["kind"], e["pid"], e["stuck_minutes"]) for e in self.log()],
            [("watcher_killed", PID_VIVO, self.coracao.TRAVADO_MINUTOS + 5)],
        )

    def test_pid_alheio_com_a_trava_presa_nao_e_morto(self):
        self.linha = "C:\\Python\\python.exe outro_programa.py"
        self.travado()
        resposta = self.guardar()
        self.assertEqual(self.mortos, [])
        self.assertEqual(self.religados, [])
        self.assertFalse(resposta["revived"])
        self.assertEqual(self.log(), [])

    def test_outro_comando_do_crew_no_pid_nao_e_morto(self):
        self.linha = "python C:\\home-repo\\scripts\\crew.py guard"
        self.travado()
        self.guardar()
        self.assertEqual(self.mortos, [])

    def test_trava_que_nao_solta_depois_de_matar_reprova_sem_subir_outro(self):
        self.travado()
        self.coracao.matar = self.mortos.append
        with self.assertRaises(self.crew.Fail) as caiu:
            self.guardar()
        self.assertIn("still held", caiu.exception.error)
        self.assertEqual(self.religados, [])

    def test_vigia_travado_sem_a_trava_religa_sem_matar(self):
        self.bater(self.coracao.TRAVADO_MINUTOS + 5)
        self.assertTrue(self.guardar()["revived"])
        self.assertEqual(self.mortos, [])
        self.assertEqual(self.religados, ["w3:p3"])

    def test_pid_morto_religa(self):
        self.linha = ""
        self.bater(2)
        self.assertTrue(self.guardar()["revived"])
        self.assertEqual(self.religados, ["w3:p3"])

    def test_vigia_religado_que_nao_bate_reprova_e_aponta_o_log(self):
        self.crew.start_watcher = self.religados.append
        relogio = types.SimpleNamespace(agora=100)
        relogio.time = lambda: relogio.agora
        relogio.sleep = lambda segundos: setattr(relogio, "agora", relogio.agora + segundos)
        with patch.object(self.crew, "time", relogio), self.assertRaises(self.crew.Fail) as caiu:
            self.guardar()
        log = self.crew.posix(os.path.join(self.crew.STATE, "watch.log"))
        self.assertEqual(caiu.exception.error, "the watcher was started but wrote no heartbeat in 15s; see %s" % log)
        self.assertEqual(self.religados, ["w3:p3"])

    def test_cada_tipo_de_trabalho_sozinho_ja_pede_o_vigia(self):
        fontes = {
            "workers": (self.crew, "workers"),
            "fichas": (self.crew.module("crew_avise"), "fichas"),
            "pedidos": (self.crew.module("crew_mesclar"), "pedidos"),
            "pendentes": (self.crew.module("crew_fila"), "pendentes"),
        }
        for unica in (None, *fontes):
            with self.subTest(unica), contextlib.ExitStack() as trocas:
                for nome, (modulo, funcao) in fontes.items():
                    trocas.enter_context(patch.object(modulo, funcao, return_value=[nome] if nome == unica else []))
                self.assertEqual(self.coracao.ha_trabalho(), [unica] if unica else [])

    def test_o_comando_guard_usa_o_coracao(self):
        self.coracao.guardar = lambda espera: dict(ok=True, espera=espera)
        self.assertEqual(self.crew.cmd_guard(types.SimpleNamespace(wait=15)), dict(ok=True, espera=15))


class ReconheceOVigia(CrewCase):
    def test_le_a_linha_de_comando_de_um_processo_de_verdade(self):
        coracao = self.crew.module("crew_coracao")
        marcador = "processo-de-teste-do-coracao"
        comando = [sys.executable, "-c", "import sys; sys.stdin.read()", marcador]
        with subprocess.Popen(comando, stdin=subprocess.PIPE) as filho:
            self.assertIn(marcador, coracao.linha_de_comando(filho.pid))
            self.assertFalse(coracao.e_o_vigia(filho.pid))

    def test_no_windows_pergunta_ao_powershell_pela_linha_do_pid(self):
        coracao = self.crew.module("crew_coracao")
        resposta = types.SimpleNamespace(stdout=VIGIA)
        with (
            patch.object(coracao, "os", types.SimpleNamespace(name="nt")),
            patch.object(coracao.subprocess, "run", return_value=resposta) as rodar,
        ):
            self.assertEqual(coracao.linha_de_comando(PID_VIVO), VIGIA)
        rodar.assert_called_once_with(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "(Get-CimInstance Win32_Process -Filter 'ProcessId=4242').CommandLine",
            ],
            capture_output=True,
            text=True,
            errors="replace",
            creationflags=0x08000000,
        )

    def test_fora_do_windows_le_a_linha_do_pid_como_texto(self):
        coracao = self.crew.module("crew_coracao")
        resposta = types.SimpleNamespace(stdout=VIGIA)
        with (
            patch.object(coracao, "os", types.SimpleNamespace(name="posix")),
            patch.object(coracao.subprocess, "run", return_value=resposta) as rodar,
        ):
            self.assertEqual(coracao.linha_de_comando(PID_VIVO), VIGIA)
        rodar.assert_called_once_with(
            ["ps", "-o", "args=", "-p", "4242"], capture_output=True, text=True, errors="replace"
        )

    def test_reconhece_so_o_comando_watch_do_crew(self):
        coracao = self.crew.module("crew_coracao")
        for linha, vigia in [
            (VIGIA, True),
            ("python scripts/crew.py watch", True),
            ("python crew.py guard", False),
            ("python crew.py watcher", False),
            ("", False),
        ]:
            coracao.linha_de_comando = lambda pid, linha=linha: linha
            self.assertEqual(coracao.e_o_vigia(1), vigia, linha)


if __name__ == "__main__":
    unittest.main()
