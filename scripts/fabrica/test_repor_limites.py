import os
import unittest
from unittest.mock import patch

from scripts.fabrica import passo
from scripts.fabrica.test_repor import COMENTARIOS, PR, REVIEW, ROTA, Cenario, pagina, rodada


class Limites(Cenario):
    def test_execucao_de_outro_commit_nao_conta_como_revisao_deste(self):
        self.r[ROTA] = pagina(rodada("completed", "f" * 40))
        self.agenda()
        self.assertEqual(self.edicoes(), [("--remove-label", REVIEW), ("--add-label", REVIEW)])
        self.preparar()
        self.r[ROTA] = pagina(rodada("completed", "f" * 40))
        self.r[PR]["labels"].append(dict(name="agent:blocked"))
        self.agenda()
        self.assertIn("preso sem execução", self.r[COMENTARIOS][0]["body"])

    def test_teto_do_dia_passado_nao_repoe(self):
        for usadas, edicoes in ((1, 2), (2, 0), (3, 0)):
            with self.subTest(usadas=usadas), patch.dict(os.environ, FABRICA_TETO="2"):
                self.preparar()
                self.hoje.return_value = usadas
                self.agenda()
                self.assertEqual(len(self.edicoes()), edicoes)

    def test_conta_do_dia_segue_o_interruptor_da_fila(self):
        for valor, ligada in (("ligada", True), ("", False)):
            with self.subTest(valor=valor), patch.dict(os.environ, FABRICA_FILA=valor):
                self.preparar()
                self.agenda()
                self.assertIs(self.hoje.call_args.args[1], ligada)

    def test_recibo_com_outro_texto_nao_retira(self):
        for corpo in ("", "~"):
            with self.subTest(corpo=corpo):
                self.preparar()
                with patch.object(passo, "reposta", side_effect=[None, *[dict(body=corpo)] * 9]):
                    self.agenda()
                self.assertFalse(self.edicoes())


if __name__ == "__main__":
    unittest.main()
