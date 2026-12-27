import unittest
from unittest import mock

from scripts.posts_x import vps_postar


class ChromeCongelado(unittest.TestCase):
    def setUp(self):
        self.pedidos, self.estado, self.falha = [], "frozen", 0
        remendo = mock.patch.object(vps_postar.subprocess, "run", self.rodar)
        remendo.start()
        self.addCleanup(remendo.stop)

    def rodar(self, comando, **_):
        self.pedidos.append(comando[2])
        return mock.Mock(stdout=f"{self.estado}\n", returncode=self.falha if comando[2] == "thaw" else 0)

    def test_acorda_para_postar_e_congela_de_novo_mesmo_com_erro(self):
        with self.assertRaises(ValueError), vps_postar.acordado():
            self.assertEqual(self.pedidos, ["show", "thaw"])
            raise ValueError
        self.assertEqual(self.pedidos, ["show", "thaw", "freeze"])

    def test_chrome_ja_acordado_fica_como_estava(self):
        self.estado = "running"
        with vps_postar.acordado():
            pass
        self.assertEqual(self.pedidos, ["show"])

    def test_se_nao_acordar_espera_sem_mexer_no_chrome(self):
        self.falha = 1
        with self.assertRaisesRegex(vps_postar.NaoDeu, "ESPERA: vps: "), vps_postar.acordado():
            self.fail("entrou com o Chrome congelado")
        self.assertEqual(self.pedidos, ["show", "thaw"])


if __name__ == "__main__":
    unittest.main()
