import os
import shutil
import threading
import types
import unittest

from scripts.test_crew_recursos import RecursosCase


class Leitura(RecursosCase):
    def setUp(self):
        super().setUp()
        del self.modulo.ler
        self.modulo.aqui = lambda: "vps"

    def motivo(self, script):
        self.modulo.SCRIPTS = dict(self.modulo.SCRIPTS, vps=script)
        with self.assertRaises(self.crew.Fail) as erro:
            self.modulo.ler_aqui("vps")
        return erro.exception.error

    @unittest.skipUnless(os.name == "posix" and shutil.which("sh"), "roda no sh")
    def test_leitura_que_falha_conta_o_que_o_script_disse(self):
        self.assertEqual(self.motivo("echo quebrou >&2; exit 2\n"), "quebrou")
        self.assertEqual(self.motivo("echo so-na-saida; exit 2\n"), "so-na-saida")
        self.assertEqual(self.motivo("exit 2\n"), "exit 2")


class Contas(RecursosCase):
    def test_gigabytes_saem_com_uma_casa(self):
        self.assertEqual(self.modulo.gb(5 * 2**30 + 2**28), 5.2)

    def test_worker_sem_pasta_nao_e_dono_de_trava(self):
        workers = [dict(name="sem-pasta"), dict(name="t-job", worktree="/h/worktrees/Test-job")]
        achado = self.modulo.identificar(dict(pid=7, cwd="/h/worktrees/Test-job/e2e", ha_s=1), workers)
        self.assertEqual(achado, dict(pid=7, onde="Test-job", worker="t-job", ha_s=1))


class DoisPedemAoMesmoTempo(RecursosCase):
    def test_vigia_e_ritmo_juntos_abrem_uma_leitura_so(self):
        abertas, abrindo, solta = [], threading.Event(), threading.Event()

        def disparar():
            abertas.append(1)
            abrindo.set()
            solta.wait(5)
            return types.SimpleNamespace(poll=lambda: 0)

        self.modulo.disparar = disparar
        primeiro, segundo = (threading.Thread(target=self.modulo.refresh, daemon=True) for _ in range(2))
        primeiro.start()
        self.assertTrue(abrindo.wait(5))
        segundo.start()
        segundo.join(0.3)
        self.assertTrue(segundo.is_alive())
        solta.set()
        primeiro.join(5)
        segundo.join(5)
        self.assertEqual((len(abertas), primeiro.is_alive(), segundo.is_alive()), (1, False, False))
