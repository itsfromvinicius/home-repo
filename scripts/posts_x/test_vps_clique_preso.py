import contextlib
import io
import unittest
from unittest import mock

from scripts.posts_x import destino, vps_tela, vps_vigia
from scripts.posts_x.test_site import navegador_existe
from scripts.posts_x.test_vps import ComVps, navegador
from scripts.posts_x.veredito_do_robo import veredito


@unittest.skipUnless(navegador_existe(), "sem Chromium nem Playwright neste ambiente")
class CliquePreso(ComVps):
    def setUp(self):
        super().setUp()
        self.post(("one", 0))
        prazo = mock.patch.object(vps_tela, "PRAZO_DO_CLIQUE_MS", 700)
        prazo.start()
        self.addCleanup(prazo.stop)

    def clicar_uma_vez(self, falha):
        with mock.patch.object(vps_tela, "clicar", wraps=vps_tela.clicar) as clicar:
            fase = veredito(self.enviar(falha))[0]
            parado = (self.pasta / destino.PARADO).exists()
            self.assertNotIn("SAIU", self.enviar())
        self.assertEqual(clicar.call_count, 1)
        return fase, len(self.falso.envios), parado

    def test_o_clique_ja_esta_escrito_antes_de_clicar(self):
        cru, escrito = io.BytesIO(), []
        clicar = vps_tela.clicar

        def olhar_e_clicar(*partes):
            escrito.append(cru.getvalue().decode().splitlines())
            clicar(*partes)

        saida = io.TextIOWrapper(cru, encoding="utf-8")
        with mock.patch.object(vps_tela, "clicar", olhar_e_clicar), contextlib.redirect_stdout(saida):
            self.assertIn("SAIU", self.enviar())
        self.assertEqual([linhas[-1:] for linhas in escrito], [["CLIQUE"]])

    def test_vigia_que_nao_liga_desiste_antes_do_clique(self):
        with mock.patch.object(vps_vigia, "vigiar", side_effect=RuntimeError("a página trocou")):
            self.assertNotIn(veredito(self.enviar())[0], ("saiu", "duvida"))
        self.assertEqual((self.falso.envios, self.anotadas()), ([], []))
        self.assertIn("SAIU", self.enviar())

    def test_recado_de_sucesso_em_alerta_nao_vira_duvida(self):
        self.assertEqual(self.clicar_uma_vez("alerta_no_clique"), ("saiu", 1, False))
        self.assertEqual([linha["link"] is None for linha in self.anotadas()], [False])

    def test_captcha_com_o_post_visivel_sai_e_so_para_o_proximo(self):
        self.assertEqual(self.clicar_uma_vez("captcha_no_clique"), ("saiu", 1, False))
        self.falso.falha = "captcha_ao_abrir"
        with navegador() as pagina, self.assertRaisesRegex(vps_tela.Bloqueio, "captcha"):
            vps_tela.abrir(pagina, self.falso.base)

    def test_limite_que_some_logo_com_o_post_recusado_fica_em_duvida_e_para(self):
        self.assertEqual(self.clicar_uma_vez("limite_no_clique"), ("duvida", 0, True))
        self.assertIn(f"/{vps_tela.conta.ARROBA}", self.falso.abertas)

    def test_limite_que_fica_com_o_post_recusado_ainda_para(self):
        self.assertEqual(self.clicar_uma_vez("limite_que_fica"), ("duvida", 0, True))
        self.assertIn("limitou", (self.pasta / destino.PARADO).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
