import contextlib
import io
import os
import signal
import subprocess
import sys
import threading
import time
import types
from unittest import mock

from scripts.test_crew import CHIEF
from scripts.test_crew_fila import SEM_MEMORIA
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
        self.leituras, self.abertos_agora = [], []
        self.crew.module("crew_recursos").refresh = lambda: self.leituras.append(1)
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
        self.assertEqual(comando[-3:], ["fila", "--andar", "--leve"])
        self.assertEqual(opcoes["env"]["HERDR_PANE_ID"], NOVO)
        self.assertEqual(opcoes["cwd"], self.crew.ROOT)

    def test_o_filho_nasce_fora_do_grupo_do_vigia_em_cada_sistema(self):
        self.encher("um")
        for sistema, esperado in (("posix", (True, None)), ("nt", (None, 0x08000200))):
            self.modulo.os = types.SimpleNamespace(name=sistema, path=os.path)
            self.ritmo.abrir()
            _, opcoes = self.abertos_agora[-1]
            self.assertEqual((opcoes.get("start_new_session"), opcoes.get("creationflags")), esperado)

    def test_o_ritmo_e_de_20_s_em_fio_que_nao_segura_a_saida(self):
        self.assertEqual(self.modulo.PASSO_SEGUNDOS, 20)
        self.assertTrue(self.ritmo.fio.daemon)

    def test_o_log_leva_so_o_fim_do_que_o_filho_disse(self):
        ditos = []
        self.modulo.dizer = ditos.append
        with open(self.modulo.registro(), "w", encoding="utf-8") as f:
            f.write("a" + "b" * 500)
        self.ritmo.processo = Processo(1)
        self.assertFalse(self.ritmo.ocupado())
        self.assertEqual(ditos, ["a rodada da Fila falhou: " + "b" * 500])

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

    def test_leitura_de_recursos_que_falha_vai_para_o_log(self):
        self.assertEqual(self.passo(), "")
        self.crew.module("crew_recursos").refresh = lambda: "sem ssh"
        self.assertIn("sem ssh", self.passo())

    def test_falha_ja_contada_nao_se_repete_com_a_fila_vazia(self):
        self.encher("um")
        self.passo()
        self.processo.codigo = 1
        self.crew.module("crew_fila").gravar([])
        self.assertIn("falhou", self.passo())
        self.assertEqual(self.passo(), "")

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
        self.assertIsInstance(
            coracao.ritmo(self.coracao, types.SimpleNamespace(rounds=0)),
            self.modulo.Ritmo,
        )
        self.assertNotIsInstance(
            coracao.ritmo(self.coracao, types.SimpleNamespace(rounds=1)),
            self.modulo.Ritmo,
        )
        with mock.patch.dict(os.environ, CREW_CHIEF_EM="vps"):
            self.assertNotIsInstance(
                coracao.ritmo(self.coracao, types.SimpleNamespace(rounds=0)),
                self.modulo.Ritmo,
            )


class VigiaDoEnsaio(FilaQueCai):
    def test_no_ensaio_do_chief_nao_tem_ritmo(self):
        coracao, vivo = self.crew.module("crew_coracao"), types.SimpleNamespace(rounds=0)
        ritmo = self.crew.module("crew_fila_ritmo").Ritmo
        with mock.patch.dict(os.environ, CREW_VIGIA_DO_ENSAIO="1", CREW_STATE_DIR=self.state):
            self.assertNotIsInstance(coracao.ritmo(None, vivo), ritmo)
        self.assertIsInstance(coracao.ritmo(None, vivo), ritmo)


class PassoLeve(FilaQueCai):
    def setUp(self):
        super().setUp()
        self.passo, self.tentadas, self.fechamentos = "herdr", [], []
        self.crew.module("crew_fecha_sozinho").o_primeiro_que_der = lambda *a: self.fechamentos.append(1)

    def falhar(self, pedido):
        self.tentadas.append(pedido.task)
        raise self.crew.Fail(self.passo, "caiu")

    def andar(self, leve):
        self.crew.module("crew_fila").rodada(leve)

    def tentar_tres_vezes(self, passo):
        self.passo = passo
        self.encher("um")
        self.crew.cmd_spawn = self.falhar
        for _ in range(3):
            self.andar(leve=True)
        leves = len(self.tentadas)
        self.andar(leve=False)
        return leves, len(self.tentadas)

    def test_abertura_que_falhou_so_repete_na_rodada_do_vigia(self):
        self.assertEqual(self.tentar_tres_vezes("herdr"), (1, 2))
        self.assertIn("caiu", self.esperas()["t-um"])

    def test_sem_dizer_leve_a_rodada_e_a_completa(self):
        self.encher("um")
        self.crew.cmd_spawn = self.falhar
        for _ in range(2):
            self.crew.module("crew_fila").andar()
        self.assertEqual(len(self.tentadas), 2)

    def test_falha_do_worktree_que_nao_deixa_sobra_tambem_espera_a_rodada(self):
        self.assertEqual(self.tentar_tres_vezes("worktree"), (1, 2))

    def test_a_queda_de_uma_nao_segura_a_outra_no_passo_leve(self):
        self.encher("um", "dois")
        self.crew.cmd_spawn = self.falhar
        self.andar(leve=True)
        self.andar(leve=True)
        self.assertEqual(sorted(self.tentadas), ["dois", "um"])

    def test_o_comando_leve_chega_ate_a_rodada(self):
        self.encher("um")
        self.crew.cmd_spawn = self.falhar
        for _ in range(3):
            self.fila(andar=True, leve=True)
        self.assertEqual(len(self.tentadas), 1)
        self.fila(andar=True)
        self.assertEqual(len(self.tentadas), 2)

    def test_o_passo_leve_nao_fecha_ocioso(self):
        self.encher("um")
        self.crew.cmd_spawn = self.falhar
        self.recursos(folga=False, motivo=SEM_MEMORIA)
        self.andar(leve=True)
        self.assertEqual(self.fechamentos, [])
        self.andar(leve=False)
        self.assertEqual(self.fechamentos, [1])


FILHO = """
import importlib.util, subprocess, sys, types
spec = importlib.util.spec_from_file_location("crew", sys.argv[1])
crew = importlib.util.module_from_spec(spec)
spec.loader.exec_module(crew)
crew.STATE, crew.EVENTS = sys.argv[2], sys.argv[3]
crew.module("crew_fila_ritmo").LIMITE_SEGUNDOS = float(sys.argv[4])

def presa(leve):
    with crew.module("crew_fila_abrir").vez() as livre:
        neto = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        print(livre, neto.pid, flush=True)
        neto.wait(float(sys.argv[5]))

crew.module("crew_fila").rodada = presa
crew.module("crew_fila").comando(types.SimpleNamespace(liberar=None, andar=True, leve=sys.argv[6] == "leve"))
"""


class PrazoDaRodada(FilaQueCai):
    def setUp(self):
        super().setUp()
        self.modulo = self.crew.module("crew_fila_ritmo")

    def estourar(self, sistema, grupo):
        feitos = []
        self.modulo.os = types.SimpleNamespace(
            name=sistema,
            getpid=lambda: 50,
            getpgrp=lambda: grupo,
            killpg=lambda *a: feitos.append(a),
            _exit=lambda codigo: feitos.append(codigo),
        )
        self.modulo.estourar()
        return feitos

    def test_so_derruba_o_grupo_que_e_dele(self):
        self.assertEqual(self.estourar("posix", 50), [(50, signal.SIGKILL), 1])
        for sistema, grupo in (("posix", 40), ("posix", 60), ("nt", 50)):
            self.assertEqual(self.estourar(sistema, grupo), [1])

    def test_o_aviso_diz_os_10_min(self):
        self.estourar("posix", 40)
        self.modulo.LIMITE_SEGUNDOS = 599
        self.estourar("posix", 40)
        avisos = [e["texto"] for e in self.crew.read_events() if e["kind"] == "fila_falha"]
        self.assertEqual(len(avisos), 2)
        for minutos, aviso in zip((10, 9), avisos, strict=True):
            self.assertIn("passou de %d min presa" % minutos, aviso)

    def test_o_relogio_e_de_600_s_e_nao_segura_a_saida(self):
        relogios = []

        def relogio(segundos, acao):
            relogios.append(types.SimpleNamespace(segundos=segundos, acao=acao, start=int, cancel=int, daemon=False))
            return relogios[-1]

        self.modulo.threading = types.SimpleNamespace(Timer=relogio)
        with self.modulo.prazo():
            (armado,) = relogios
        self.assertEqual((armado.segundos, armado.acao, armado.daemon), (600, self.modulo.estourar, True))


class RodadaPresaSemVigia(FilaQueCai):
    def filho(self, limite, dura, modo="leve"):
        comando = [sys.executable, "-c", FILHO, self.crew.__file__, self.state, self.crew.EVENTS]
        processo = subprocess.Popen(
            [*comando, str(limite), str(dura), modo],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            start_new_session=True,
        )
        self.addCleanup(processo.stdout.close)
        self.addCleanup(self.encerrar, processo)
        livre, neto = processo.stdout.readline().split()
        self.assertEqual(livre, "True")
        return processo, int(neto)

    def encerrar(self, processo):
        with contextlib.suppress(ProcessLookupError):
            os.killpg(processo.pid, signal.SIGKILL)
        processo.wait()

    def test_o_filho_preso_avisa_e_se_encerra_mesmo_sem_o_vigia_que_o_abriu(self):
        self.encher("um")
        processo, neto = self.filho(limite=1.5, dura=60)
        self.rodadas()
        self.assertEqual(self.abertos(), [])
        self.assertNotEqual(processo.wait(20), 0)
        (aviso,) = [e for e in self.crew.read_events() if e["kind"] == "fila_falha"]
        self.assertIn("presa", aviso["texto"])
        limite = time.monotonic() + 5
        while self.vivo(neto) and time.monotonic() < limite:
            time.sleep(0.05)
        self.assertFalse(self.vivo(neto))
        self.rodadas()
        self.assertEqual(self.abertos(), ["t-um"])

    def vivo(self, pid):
        try:
            with open("/proc/%d/stat" % pid, encoding="utf-8") as f:
                return f.read().rpartition(")")[2].split()[0] != "Z"
        except OSError:
            return False

    def test_rodada_completa_pedida_a_mao_nao_tem_prazo(self):
        processo, _ = self.filho(limite=0.2, dura=1.5, modo="completa")
        with self.assertRaises(subprocess.TimeoutExpired):
            processo.wait(0.8)

    def test_rodada_que_termina_no_prazo_desarma_o_aviso(self):
        ritmo = self.crew.module("crew_fila_ritmo")
        ritmo.LIMITE_SEGUNDOS = 0.1
        estouros = []
        ritmo.estourar = lambda: estouros.append(1)
        with ritmo.prazo():
            pass
        time.sleep(0.3)
        self.assertEqual(estouros, [])
        with ritmo.prazo():
            time.sleep(0.3)
        self.assertEqual(estouros, [1])


class TravaDaRodadaComOutroDono(FilaQueCai):
    def setUp(self):
        super().setUp()
        self.encher("um")

    @contextlib.contextmanager
    def outro_dono(self):
        fila = self.crew.module("crew_fila")
        with open(os.path.join(self.state, "_fila-rodada.lock"), "a+b") as trava:
            self.assertTrue(fila.tentar_travar(trava))
            yield

    def andar_por(self, minutos):
        for minuto in range(minutos):
            self.crew.module("crew_fila").rodada(leve=bool(minuto % 2))
            self.clock.now += 60

    def avisos(self):
        return [e["texto"] for e in self.crew.read_events() if e["kind"] == "fila_falha"]

    def test_rodada_presa_por_outro_dono_avisa_uma_vez(self):
        with self.outro_dono():
            self.andar_por(40)
        self.assertEqual(self.abertos(), [])
        (aviso,) = self.avisos()
        self.assertIn("presa há 10 min", aviso)

    def test_so_avisa_depois_do_prazo_de_quem_segura(self):
        with self.outro_dono():
            self.andar_por(10)
            self.assertEqual(self.avisos(), [])
            self.andar_por(1)
        self.assertEqual(len(self.avisos()), 1)

    def test_contagem_aberta_por_outro_processo_no_windows_nao_derruba_a_rodada(self):
        with self.outro_dono():
            self.andar_por(1)
        with mock.patch.object(os, "remove", side_effect=PermissionError("em uso")) as remover:
            self.crew.module("crew_fila").rodada()
        remover.assert_called()
        self.assertEqual(self.abertos(), ["t-um"])

    def test_trava_solta_zera_a_contagem_e_a_proxima_presa_avisa_de_novo(self):
        vez = self.crew.module("crew_fila_abrir").vez
        for _ in range(2):
            with self.outro_dono():
                self.andar_por(9)
            with vez():
                pass
        self.assertEqual(self.avisos(), [])
        for quantos in (1, 2):
            with self.outro_dono():
                self.andar_por(11)
            with vez():
                pass
            self.assertEqual(len(self.avisos()), quantos)
