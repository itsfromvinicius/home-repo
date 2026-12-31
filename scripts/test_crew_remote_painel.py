import json
import os
import unittest

from scripts import test_crew_remote


class QuedaDoSsh(unittest.TestCase):
    setUp = test_crew_remote.RemoteCrewTest.setUp
    crew = test_crew_remote.RemoteCrewTest.crew
    spawn = test_crew_remote.RemoteCrewTest.spawn
    herdr_log = test_crew_remote.RemoteCrewTest.herdr_log

    def test_queda_do_ssh_depois_do_enter_nao_cola_de_novo(self):
        self.spawn()
        with open(self.vps + "/fake_herdr.py", "a", encoding="utf-8") as f:
            f.write(
                '\nif args[:2] == ["pane", "send-keys"]:\n    open(os.path.join(home, "..", "down"), "w").close()\n'
            )
        told, _ = self.crew("tell", "home-toy", "oi")
        self.assertEqual((told["ok"], told["step"]), (False, "confirmar"), told)
        os.remove(self.vps + "/../down")
        repetido, _ = self.crew("tell", "home-toy", "oi")
        self.assertEqual((repetido["ok"], repetido["step"]), (False, "pendente"), repetido)
        coladas = [e[3] for e in self.herdr_log() if e[:2] == ["pane", "send-text"]]
        self.assertEqual(coladas.count("[chief] oi"), 1)

    def test_worker_remoto_novo_nao_herda_o_marcador_do_painel(self):
        os.makedirs(self.state)
        marca = "%s/_painel-%s.pendente" % (self.state, b"@vps:time/w1:p2".hex())
        open(marca, "w").close()
        self.spawn()
        self.assertFalse(os.path.exists(marca))
        coladas = [e for e in self.herdr_log() if e[:2] == ["pane", "send-text"]]
        self.assertEqual(len(coladas), 1)

    def test_painel_que_nao_abre_o_pi_diz_o_que_ficou_e_como_fechar(self):
        with open(self.vps + "/fake_herdr.py", encoding="utf-8") as f:
            falso = f.read()
        with open(self.vps + "/fake_herdr.py", "w", encoding="utf-8") as f:
            quebra = 'args = args[2:]\nif args[:2] == ["pane", "run"]:\n    sys.exit("painel quebrado")\n'
            f.write(falso.replace("args = args[2:]\n", quebra, 1))
        falhou, _ = self.crew("spawn", "home-repo", "toy", "--request", "x", "--done", "y")
        self.assertEqual((falhou["ok"], falhou["step"]), (False, "agent"), falhou)
        fim = " (worktree vps:%s/worktrees/home-repo-toy and state kept; fix and `close home-toy` before retrying)"
        self.assertIn("painel quebrado", falhou["error"])
        self.assertTrue(falhou["error"].endswith(fim % self.vps), falhou["error"])

    def test_tipo_do_trabalho_remoto_vem_do_pedido_ou_do_roteamento(self):
        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(raiz, "model_routing.json"), encoding="utf-8") as f:
            padrao = json.load(f)["default"]
        self.assertNotEqual(padrao, "mecanico")
        pedido = ("spawn", "home-repo", "toy", "--request", "x", "--done", "y", "--dry-run")
        self.assertEqual(self.crew(*pedido)[0]["type"], padrao)
        self.assertEqual(self.crew(*pedido, "--type", "mecanico")[0]["type"], "mecanico")
