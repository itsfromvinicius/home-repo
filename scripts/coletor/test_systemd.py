import unittest
from unittest import mock

from scripts.coletor import systemd


class Propriedades(unittest.TestCase):
    def test_pede_so_os_nomes_e_guarda_o_valor_inteiro(self):
        chamar = mock.Mock(return_value="ActiveState=active\nExecStart=python --pasta=a=b\n\n")
        lidas = systemd.propriedades("leitor-vps.timer", ["ActiveState", "ExecStart"], chamar)
        self.assertEqual(lidas, {"ActiveState": "active", "ExecStart": "python --pasta=a=b"})
        chamar.assert_called_once_with("show", "leitor-vps.timer", "--property=ActiveState", "--property=ExecStart")


if __name__ == "__main__":
    unittest.main()
