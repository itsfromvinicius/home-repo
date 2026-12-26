import pathlib
import tempfile
import unittest
from unittest import mock

from scripts import robo_prioridade as robo

GRUPO = "/user.slice/app.slice/app-com.google.Chrome-77.scope"


class Prioridade(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = pathlib.Path(pasta.name)
        self.pedidos = []
        self.pesos = {}
        for nome, valor in {"PASTA": self.pasta, "systemctl": self.systemctl, "grupo_do_chrome": lambda: GRUPO,
                            "peso_real": lambda grupo: self.pesos.get(grupo.rsplit("/", 1)[-1], 100), "print": mock.Mock()}.items():
            troca = mock.patch.object(robo, nome, valor, create=True)
            troca.start()
            self.addCleanup(troca.stop)

    def systemctl(self, *args):
        self.pedidos.append(args)
        if args[0] == "set-property":
            self.pesos[args[2]] = int(args[3].split("=")[1])
        return ""

    def test_ligar_vale_para_o_escopo_de_agora_e_para_os_proximos(self):
        self.assertEqual(robo.ligar(), 0)
        self.assertEqual(self.pesos, {"app-com.google.Chrome-77.scope": 1000})
        self.assertEqual((self.pasta / "app-com.google.Chrome-.scope.d" / robo.NOME).read_text(), "[Scope]\nCPUWeight=1000\n")
        self.assertEqual((self.pasta / "x-sai-.service.d" / robo.NOME).read_text(), "[Service]\nCPUWeight=1000\n")
        self.assertEqual(self.pedidos[0], ("daemon-reload",))

    def test_so_mexe_em_cpu_e_nunca_reinicia(self):
        robo.ligar()
        robo.desligar()
        self.assertEqual({pedido[0] for pedido in self.pedidos}, {"daemon-reload", "set-property"})

    def test_desligar_tira_so_o_que_e_nosso(self):
        alheio = self.pasta / "posts-x-publicar.service.d" / "50-separa-as-redes.conf"
        alheio.parent.mkdir()
        alheio.write_text("[Service]\n")
        robo.ligar()
        self.assertEqual(robo.desligar(), 0)
        self.assertEqual([p for p in self.pasta.rglob("*") if p.is_file()], [alheio])
        self.assertEqual(self.pesos, {"app-com.google.Chrome-77.scope": 100})

    def test_peso_que_nao_pegou_no_cgroup_reprova(self):
        self.assertEqual(robo.conferir(), 1)


class Grupo(unittest.TestCase):
    def grupo(self, cgroup, pid="9"):
        with mock.patch.object(robo, "systemctl", return_value=pid), mock.patch.object(pathlib.Path, "read_text", return_value=cgroup):
            return robo.grupo_do_chrome()

    def test_acha_pelo_processo(self):
        self.assertEqual(self.grupo(f"0::{GRUPO}\n"), GRUPO)

    def test_chrome_fechado(self):
        self.assertIsNone(self.grupo("", pid="0"))

    def test_grupo_dos_agentes_e_recusado(self):
        with self.assertRaises(SystemExit):
            self.grupo("0::/user.slice/app.slice/crew-herdr.service\n")


if __name__ == "__main__":
    unittest.main()
