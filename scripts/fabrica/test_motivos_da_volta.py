import unittest

from scripts.fabrica import decisao, diagnostico, motivos_da_volta


class Tabela(unittest.TestCase):
    def test_todo_motivo_que_a_fabrica_grava_tem_frase(self):
        conhecidas = set(diagnostico.DESTINOS) - {diagnostico.DESCONHECIDA}
        self.assertEqual(set(motivos_da_volta.DAS_CAUSAS), conhecidas)
        do_dono = {causa for causa, d in decisao.DECISOES.items() if d.quem == "dono"}
        self.assertEqual(motivos_da_volta.CAUSAS_DO_DONO, do_dono)


if __name__ == "__main__":
    unittest.main()
