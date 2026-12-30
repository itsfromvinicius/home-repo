import unittest
from unittest import mock

from scripts.posts_x import destino, site, vps_tela
from scripts.posts_x.test_site import navegador_existe
from scripts.posts_x.test_vps import ComVps
from scripts.posts_x.veredito_do_robo import veredito

OUTRA_CONTA = "a conta aberta na VPS não é a certa"


@unittest.skipUnless(navegador_existe(), "sem Chromium nem Playwright neste ambiente")
class LimiteQuePisca(ComVps):
    def fase_e_parado(self, falha):
        return veredito(self.enviar(falha))[0], (self.pasta / destino.PARADO).exists()

    def test_limite_que_some_com_o_post_recusado_para_o_robo_depois_de_olhar_o_perfil(self):
        self.post(("one", 0))
        self.assertEqual(self.fase_e_parado("pisca_limite"), ("duvida", True))
        self.assertIn("limitou", (self.pasta / destino.PARADO).read_text(encoding="utf-8"))
        self.assertEqual(self.falso.envios, [])
        self.assertIn(f"/{vps_tela.conta.ARROBA}", self.falso.abertas)
        self.assertIn(destino.PARADO, self.enviar())

    def test_limite_que_some_no_meio_da_thread_para_o_robo_e_guarda_o_que_saiu(self):
        self.post(("one", 0), ("two", 0))
        self.assertEqual(self.fase_e_parado("pisca_limite_metade"), ("duvida", True))
        self.assertEqual([linha["link"] is None for linha in self.anotadas()], [False, True])

    def test_limite_que_some_com_o_post_so_no_perfil_sai_sem_parar(self):
        self.post(("one", 0))
        self.assertEqual(self.fase_e_parado("pisca_limite_so_no_perfil"), ("saiu", False))

    def test_depois_do_limite_so_um_aviso_mais_especifico_troca_o_motivo(self):
        procurar = vps_tela._procurar
        for erro, motivo in (
            (TimeoutError(), vps_tela.LIMITOU),
            (vps_tela.Bloqueio(destino.SESSAO_CAIU), vps_tela.LIMITOU),
            (vps_tela.Bloqueio(site.PEDIU), site.PEDIU),
            (vps_tela.Bloqueio(OUTRA_CONTA), OUTRA_CONTA),
        ):

            def procurar_e_cair(*partes, erro=erro):
                procurar(*partes)
                raise erro

            with self.subTest(repr(erro)), mock.patch.object(vps_tela, "_procurar", procurar_e_cair):
                self.setUp()
                self.post(("one", 0))
                self.assertEqual(self.fase_e_parado("pisca_limite"), ("duvida", True))
                self.assertEqual((self.pasta / destino.PARADO).read_text(encoding="utf-8"), motivo)

    def test_aviso_que_so_pisca_no_perfil_ou_na_thread_para_o_robo(self):
        for falha, partes, sem_link in (
            ("pisca_no_perfil", [("one", 0)], [True]),
            ("pisca_na_thread", [("one", 0), ("two", 0)], [False, True]),
        ):
            with self.subTest(falha):
                self.setUp()
                self.post(*partes)
                self.assertEqual(self.fase_e_parado(falha), ("duvida", True))
                self.assertEqual((self.pasta / destino.PARADO).read_text(encoding="utf-8"), vps_tela.LIMITOU)
                self.assertEqual([linha["link"] is None for linha in self.anotadas()], sem_link)
                self.assertEqual(len(self.falso.envios), 1)

    def test_post_perdido_sem_aviso_nao_para_o_robo(self):
        self.post(("one", 0))
        self.assertEqual(self.fase_e_parado("perdido"), ("duvida", False))


if __name__ == "__main__":
    unittest.main()
