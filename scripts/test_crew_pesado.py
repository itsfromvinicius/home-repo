import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

from scripts import crew_pesado


class Crew:
    def __init__(self, estado):
        self.STATE = estado
        self.eventos = []
        self.ocupada = []

    def now(self):
        return "agora"

    def emit(self, tipo, nome, **extra):
        self.eventos.append((tipo, nome, extra))

    def module(self, nome):
        if nome == "crew_coletas":
            return mock.Mock(em_andamento=lambda: list(self.ocupada))
        from scripts import crew_fila

        crew_fila.Fail = crew_pesado.Fail
        return crew_fila


class FakeFail(Exception):
    pass


class PastaTest(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        self.crew = Crew(self.pasta.name)
        for patch in (
            mock.patch.object(crew_pesado, "crew", self.crew),
            mock.patch.object(crew_pesado, "Fail", FakeFail),
            mock.patch.object(crew_pesado, "SONDA_SEGUNDOS", 0.02),
            mock.patch.object(crew_pesado, "memoria_livre_gib", lambda: 99),
            mock.patch.object(crew_pesado, "envolver", lambda cmd, dono: cmd),
        ):
            patch.start()
            self.addCleanup(patch.stop)


class PesadoTest(PastaTest):
    def log(self):
        with open(os.path.join(self.pasta.name, "_log", "pesado.jsonl"), encoding="utf-8") as f:
            return [json.loads(x) for x in f]

    def dormir(self, segundos):
        return [sys.executable, "-c", "import time; time.sleep(%s)" % segundos]

    def test_roda_o_comando_registra_e_devolve_o_codigo(self):
        rc = crew_pesado.rodar([sys.executable, "-c", "raise SystemExit(7)"], "normal", 2, 5)
        self.assertEqual(rc, 7)
        self.assertEqual(self.log()[0]["rc"], 7)
        self.assertEqual(self.crew.eventos[0][0], "pesado")
        self.assertEqual(os.listdir(os.path.join(self.pasta.name, "_pesado")), ["vez.json.lock"])

    def test_sem_memoria_espera(self):
        with mock.patch.object(crew_pesado, "memoria_livre_gib", lambda: 1):
            fim = []
            t = threading.Thread(target=lambda: fim.append(crew_pesado.rodar(self.dormir(0), "normal", 2, 5)))
            t.start()
            t.join(0.3)
            self.assertTrue(t.is_alive())
        t.join(5)
        self.assertEqual(fim, [0])
        self.assertGreater(self.log()[0]["espera_s"], -1)

    def test_espera_a_coleta_acabar_avisa_uma_vez_e_depois_roda(self):
        for prioridade in ("normal", "dono"):
            self.crew.ocupada, fim, erro = ["radar.service"], [], io.StringIO()
            with self.subTest(prioridade=prioridade), contextlib.redirect_stderr(erro):
                t = threading.Thread(
                    target=lambda p=prioridade, f=fim: f.append(crew_pesado.rodar(self.dormir(0), p, 2, 5))
                )
                t.start()
                t.join(0.4)
                self.assertTrue(t.is_alive())
                self.crew.ocupada = []
                t.join(5)
                self.assertEqual(fim, [0])
                self.assertEqual(erro.getvalue().count("radar.service"), 1)

    def test_no_maximo_n_juntas_e_o_dono_passa_na_frente(self):
        ordem = []

        def uma(nome, prio, segundos):
            crew_pesado.rodar(self.dormir(segundos), prio, 1, 5)
            ordem.append(nome)

        ta = threading.Thread(target=uma, args=("a", "normal", 0.8))
        ta.start()
        time.sleep(0.3)
        tb = threading.Thread(target=uma, args=("b", "normal", 0))
        tb.start()
        time.sleep(0.1)
        tc = threading.Thread(target=uma, args=("c", "dono", 0))
        tc.start()
        for t in (ta, tb, tc):
            t.join(10)
        self.assertEqual(ordem, ["a", "c", "b"])

    def test_ficha_de_processo_morto_nao_segura_a_vaga(self):
        os.makedirs(os.path.join(self.pasta.name, "_pesado"))
        morta = dict(id="morta", pid=2**22 + 1, em=0, estado="roda", prioridade="normal", comando="x", worker="w")
        crew_pesado.gravar(morta)
        self.assertEqual(crew_pesado.rodar(self.dormir(0), "normal", 1, 5), 0)

    def test_codigo_de_sinal_vira_128_mais_o_sinal(self):
        rc = crew_pesado.rodar(["sh", "-c", "kill -9 $$"], "normal", 2, 5)
        self.assertEqual(rc, 137)

    def test_o_log_nao_guarda_argumentos(self):
        crew_pesado.rodar(["true", "--token=TESTE"], "normal", 2, 5)
        self.assertNotIn("TESTE", json.dumps(self.log()))

    def test_o_comando_recebe_o_pedido_e_a_espera(self):
        self.assertEqual(
            crew_pesado.rodar(
                ["sh", "-c", 'test -n "$CREW_PESADO_ID" && test "$CREW_PESADO_ESPERA_S" -ge 0'], "normal", 2, 5
            ),
            0,
        )

    def test_a_vaga_segue_o_comando_e_nao_o_pesado(self):
        os.makedirs(os.path.join(self.pasta.name, "_pesado"))
        filho = subprocess.Popen(self.dormir(5))
        self.addCleanup(filho.kill)
        ficha = dict(
            id="x", pid=2**22 + 1, filho=filho.pid, em=0, estado="roda", prioridade="normal", comando="x", worker="w"
        )
        crew_pesado.gravar(ficha)
        self.assertFalse(
            crew_pesado.minha_vez(dict(id="y", pid=os.getpid(), em=1, estado="espera", prioridade="normal"), 1, 5)
        )

    def test_traco_traco_antes_do_comando(self):
        from importlib import reload

        reload(crew_pesado)
        self.assertEqual(
            crew_pesado.envolver(["-p", "MemoryMax=infinity"], False)[-3:], ["--", "-p", "MemoryMax=infinity"]
        )

    def test_envoltura_limita_memoria_e_prioriza_o_dono(self):
        from importlib import reload

        reload(crew_pesado)
        normal = crew_pesado.envolver(["x"], False)
        dono = crew_pesado.envolver(["x"], True)
        self.assertEqual(normal[:3], ["nice", "-n", "19"])
        self.assertIn("MemoryMax=3G", normal)
        self.assertEqual(dono[:3], ["nice", "-n", "5"])
        self.assertIn("CPUWeight=1000", dono)

    def test_quem_tem_vaga_no_seu_limite_nao_fica_preso_atras_de_quem_nao_tem(self):
        os.makedirs(crew_pesado.pasta())
        base = dict(pid=os.getpid(), prioridade="normal", comando="x", worker="w")
        for n in range(3):
            crew_pesado.gravar(dict(base, id="roda%d" % n, em=n, estado="roda"))
        primeira = dict(base, id="limite3", em=10, estado="espera")
        segunda = dict(base, id="limite4", em=11, estado="espera")
        crew_pesado.gravar(primeira)
        crew_pesado.gravar(segunda)
        self.assertFalse(crew_pesado.minha_vez(primeira, 3, 5))
        self.assertTrue(crew_pesado.minha_vez(segunda, 4, 5))


class VagaDaRodadaLongaTest(PastaTest):
    def setUp(self):
        super().setUp()
        self.carga = 5.0
        patch = mock.patch.object(crew_pesado.os, "getloadavg", lambda: (99.0, self.carga, 99.0))
        patch.start()
        self.addCleanup(patch.stop)
        os.makedirs(os.path.join(self.pasta.name, "_pesado"))

    def rodando(self, *minutos):
        for i, m in enumerate(minutos):
            crew_pesado.gravar(dict(self.ficha("r%d" % i), estado="roda", comeco=time.time() - m * 60))

    def ficha(self, nome, prioridade="normal", em=1):
        return dict(id=nome, pid=os.getpid(), em=em, estado="espera", prioridade=prioridade, comando="x", worker="w")

    def entra(self, maximo=2):
        return crew_pesado.minha_vez(self.ficha("nova"), maximo, 5)

    def test_duas_curtas_seguram_as_duas_vagas(self):
        self.rodando(9, 1)
        self.assertFalse(self.entra())

    def test_a_que_passou_de_10_min_deixa_de_contar(self):
        self.rodando(11, 1)
        self.assertTrue(self.entra())

    def test_so_uma_longa_deixa_de_contar(self):
        self.rodando(50, 40, 30)
        self.assertFalse(self.entra())

    def test_nunca_passa_de_tres_juntas(self):
        self.rodando(50, 40)
        self.assertTrue(self.entra())
        self.assertFalse(crew_pesado.minha_vez(self.ficha("quarta"), 2, 5))

    def test_carga_no_limite_ainda_entra_e_acima_dele_nao(self):
        self.rodando(50, 1)
        self.carga = 12.1
        self.assertFalse(self.entra())
        self.carga = 12.0
        self.assertTrue(self.entra())

    def test_o_limite_da_fila_nao_solta_a_rodada_pesada(self):
        self.rodando(50, 1)
        self.carga = 12.1
        with mock.patch.object(crew_pesado.crew.module("crew_fila"), "CARGA_MAXIMA", 99.0):
            self.assertFalse(self.entra())

    def test_carga_alta_nao_tira_as_duas_vagas_de_sempre(self):
        self.rodando(50)
        self.carga = 40.0
        self.assertTrue(self.entra())

    def test_sem_memoria_a_longa_nao_abre_vaga(self):
        self.rodando(50, 1)
        with mock.patch.object(crew_pesado, "memoria_livre_gib", lambda: 4.9):
            self.assertFalse(self.entra())

    def test_com_a_memoria_exata_ja_entra(self):
        with mock.patch.object(crew_pesado, "memoria_livre_gib", lambda: 5):
            self.assertTrue(self.entra())

    def test_a_vaga_da_longa_vai_primeiro_para_o_dono(self):
        self.rodando(50, 1)
        crew_pesado.gravar(self.ficha("dono", "dono", em=9))
        self.assertFalse(self.entra())
        self.assertTrue(crew_pesado.minha_vez(self.ficha("dono", "dono", em=9), 2, 5))

    def test_quem_pede_uma_por_vez_continua_sozinho(self):
        self.rodando(50)
        self.assertFalse(self.entra(maximo=1))

    def test_ficha_antiga_sem_a_hora_do_comeco_conta_como_vaga(self):
        for nome in ("a", "b"):
            crew_pesado.gravar(dict(self.ficha(nome), estado="roda"))
        self.assertFalse(self.entra())

    def test_a_hora_conta_do_comeco_e_nao_da_entrada_na_fila(self):
        velha = self.ficha("velha", em=time.time() - 3600)
        self.assertTrue(crew_pesado.minha_vez(velha, 2, 5))
        self.rodando(1)
        self.assertFalse(self.entra())


class LimitesDiferentesTest(PastaTest):
    def setUp(self):
        super().setUp()
        os.makedirs(crew_pesado.pasta())
        self.agora = 1_000_000.0
        for patch in (
            mock.patch.object(crew_pesado.time, "time", lambda: self.agora),
            mock.patch.object(crew_pesado, "carga_permite", lambda: True),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def ficha(self, nome, em, prioridade="normal", **extra):
        ficha = dict(id=nome, pid=os.getpid(), em=em, estado="espera", prioridade=prioridade, comando="x", worker="w")
        ficha.update(extra)
        crew_pesado.gravar(ficha)
        return ficha

    def tres_rodando(self):
        for n in range(3):
            self.ficha("roda%d" % n, n, estado="roda", comeco=self.agora)

    def acabar(self, nome):
        os.remove(os.path.join(crew_pesado.pasta(), nome + ".json"))

    def vez(self, ficha, maximo):
        return crew_pesado.minha_vez(ficha, maximo, 5)

    def test_passa_ate_10_minutos_e_depois_segura_a_fila(self):
        self.tres_rodando()
        menor = self.ficha("menor", 10)
        self.assertFalse(self.vez(menor, 3))
        self.agora += 599
        self.assertFalse(self.vez(menor, 3))
        self.assertTrue(self.vez(self.ficha("antes", 11), 4))
        self.acabar("antes")
        self.agora += 1
        self.assertFalse(self.vez(self.ficha("depois", 12), 4))

    def test_o_de_limite_menor_nao_espera_para_sempre(self):
        self.tres_rodando()
        menor = self.ficha("menor", 10)
        self.assertFalse(self.vez(menor, 3))
        passaram = 0
        for n in range(50):
            self.agora += 60
            self.tres_rodando()
            passaram += self.vez(self.ficha("maior", 11 + n), 4)
            self.acabar("maior")
            self.assertFalse(self.vez(menor, 3))
        self.assertEqual(passaram, 9)
        self.acabar("roda0")
        self.assertTrue(self.vez(menor, 3))

    def test_o_tempo_na_fila_antes_da_vez_nao_conta(self):
        self.tres_rodando()
        self.assertFalse(self.vez(self.ficha("menor", self.agora - 3600), 3))
        self.assertTrue(self.vez(self.ficha("maior", self.agora), 4))

    def test_quem_ja_cabe_no_seu_limite_nao_e_ultrapassado(self):
        self.tres_rodando()
        self.assertFalse(self.vez(self.ficha("menor", 10), 3))
        self.acabar("roda0")
        self.assertFalse(self.vez(self.ficha("maior", 11), 4))

    def test_a_vaga_extra_da_rodada_longa_conta_para_quem_esta_na_frente(self):
        self.tres_rodando()
        self.assertFalse(self.vez(self.ficha("menor", 10), 3))
        self.ficha("roda0", 0, estado="roda", comeco=self.agora - 601)
        self.assertFalse(self.vez(self.ficha("maior", 11), 5))

    def test_passa_varios_que_nao_cabem(self):
        self.tres_rodando()
        self.assertFalse(self.vez(self.ficha("a", 10), 2))
        self.assertFalse(self.vez(self.ficha("b", 11), 3))
        self.assertTrue(self.vez(self.ficha("c", 12), 4))

    def test_normal_nao_passa_o_dono_que_nao_cabe_mas_outro_do_dono_passa(self):
        self.tres_rodando()
        self.assertFalse(self.vez(self.ficha("dono", 10, "dono"), 3))
        self.assertFalse(self.vez(self.ficha("normal", 1), 4))
        self.assertTrue(self.vez(self.ficha("dono2", 11, "dono"), 4))

    def test_ficha_sem_limite_gravado_segura_como_antes(self):
        self.tres_rodando()
        self.ficha("antiga", 10)
        self.assertFalse(self.vez(self.ficha("maior", 11), 4))

    def test_a_barreira_da_via_leve_segura_todos(self):
        self.ficha("leve-vez", 0, "dono", leve=True)
        for prioridade in ("normal", "dono"):
            self.assertFalse(self.vez(self.ficha(prioridade, 11, prioridade), 4))


if __name__ == "__main__":
    unittest.main()
