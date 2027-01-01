import unittest
from pathlib import Path
from subprocess import CalledProcessError
from unittest import mock

from scripts.fabrica import destravar


class Entrega(unittest.TestCase):
    def test_parada_escolhida_e_entregue_mesmo_se_a_varredura_falhou(self):
        texto = Path(".github/workflows/agent-destrava.yml").read_text(encoding="utf-8")
        passo = texto.split("- name: Hand the stop to the diagnosis\n")[1].split("- name:")[0]
        self.assertIn('if: "!cancelled() && steps.escolha.outputs.numero"', passo)
        self.assertIn("name: parada\n", passo)


class Varredura(unittest.TestCase):
    def test_log_com_byte_invalido_conta_como_falha_e_a_varredura_segue(self):
        cliente = mock.Mock(pedir=mock.Mock(side_effect=[[{"number": 1}, {"number": 2}, {"number": 3}], []]))
        erros = [UnicodeDecodeError("utf-8", b"\xff", 0, 1, "x"), CalledProcessError(1, "gh"), None]
        with mock.patch.object(destravar, "tratar", side_effect=erros) as tratar:
            self.assertEqual(2, destravar.varrer(mock.Mock(cliente=cliente)))
        self.assertEqual(3, tratar.call_count)


if __name__ == "__main__":
    unittest.main()
