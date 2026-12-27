import os
import unittest
from unittest import mock

from scripts.posts_x import fila, mao, robo_pc


class AvisoForaDoPainel(unittest.TestCase):
    def sessao(self, ambiente):
        with mock.patch.dict(os.environ, ambiente, clear=True), mock.patch.object(mao, "em_teste", return_value=False):
            with mock.patch.object(mao.subprocess, "run") as rodar:
                rodar.return_value.returncode = 0
                self.assertTrue(mao.avisar("oi"))
        return rodar.call_args.kwargs["env"]["CREW_HERDR_SESSION"]

    def test_o_relogio_avisa_mesmo_sem_estar_num_painel(self):
        self.assertEqual(self.sessao({"PATH": "/bin"}), "crew")

    def test_a_sessao_ja_escolhida_vale(self):
        self.assertEqual(self.sessao({"CREW_HERDR_SESSION": "outra"}), "outra")

    def test_o_chief_so_recebe_o_que_deu_errado(self):
        with mock.patch.object(mao, "avisar") as avisar:
            robo_pc._avisar(fila.PASTA, "x-posts: ROBÔ da VPS, a: Saiu")
            robo_pc._avisar(fila.PASTA, "x-posts: AVISE O DONO: ROBÔ da VPS, a: não sei se saiu")
        self.assertEqual([c.args[1] for c in avisar.call_args_list], ["home-x-posts", "chief"])


if __name__ == "__main__":
    unittest.main()
