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
