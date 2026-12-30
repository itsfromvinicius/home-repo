import json
import unittest

from scripts import crew_medidor


HORA = "2026-12-26T12:00:00Z"


def mensagem(papel, tokens):
    dados = dict(role=papel, model="claude-opus", usage=dict(output=tokens))
    return json.dumps(dict(type="message", timestamp=HORA, message=dados))


def turnos(*mensagens):
    aviso = json.dumps(dict(type="custom_message", timestamp=HORA))
    return list(crew_medidor.turnos_de_aviso([aviso, *mensagens]))


class TurnosDeAviso(unittest.TestCase):
    def test_outros_papeis_nao_contam_nem_encerram_o_aviso(self):
        for papel in ("agent", "toolResult"):
            with self.subTest(papel=papel):
                observados = turnos(mensagem(papel, 7), mensagem("assistant", 31))
                self.assertEqual([tokens for _, tokens, _, _ in observados], [31])

    def test_quarenta_mil_tokens_custam_um_dolar_antes_do_arredondamento_diario(self):
        self.assertEqual(turnos(mensagem("assistant", 40000)), [(HORA, 40000, True, 1.0)])
