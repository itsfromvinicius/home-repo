import struct
import unittest
from hashlib import sha256
from unittest import mock

from scripts.posts_x import destino, vps_postar, vps_tela, vps_video
from scripts.posts_x.test_caminhos_e_checks import png
from scripts.posts_x.test_site import navegador_existe
from scripts.posts_x.test_vps import ComVps, mp4
from scripts.posts_x.veredito_do_robo import veredito


class Medida(unittest.TestCase):
    def test_duracao_nos_dois_formatos_e_arquivo_estragado(self):
        longa = b"mvhd\x01" + bytes(19) + struct.pack(">IQ", 600, 1500)
        self.assertEqual(
            [vps_video.duracao(d) for d in (mp4(2.5), longa, b"mvhd\x00", b"nada", b"mvhd" + bytes(20))],
            [2.5, 2.5, 0, 0, 0],
        )


@unittest.skipUnless(navegador_existe(), "sem Chromium nem Playwright neste ambiente")
class VideoPelaVps(ComVps):
    def setUp(self):
        super().setUp()
        remendo = mock.patch.multiple(vps_video, ESPERA_DO_PREPARO_MS=8000, ESPERA_NO_AR=1, VOLTAS_NO_AR=2)
        remendo.start()
        self.addCleanup(remendo.stop)
        self.robo.casa.mkdir(exist_ok=True)
        (self.robo.casa / vps_video.ACEITA).write_text("video\n", encoding="utf-8")

    def com(self, *partes):
        prontas = []
        for n, anexos in enumerate(partes):
            nomes = []
            for dados in anexos:
                nomes.append(f"{sha256(dados).hexdigest()[:12]}.{'mp4' if dados[4:8] == b'ftyp' else 'png'}")
                (self.pasta / "revisar" / "img" / nomes[-1]).write_bytes(dados)
            prontas.append({"texto": f"part {n}", "imagem": nomes[0] if nomes else "", "imagens": nomes})
        primeira, *resto = prontas
        self.versao(**primeira, resposta=resto[0] if resto else None, mais=resto[1:])

    def nada_saiu(self, fim):
        self.assertEqual(veredito(fim)[0], "nao_saiu", fim)
        self.assertEqual((self.falso.envios, self.anotadas()), ([], []))
        self.assertFalse((self.pasta / destino.PARADO).exists())

    def test_sai_em_qualquer_parte_uma_vez_e_com_print(self):
        for formato in ([[mp4()]], [[mp4()], []], [[png(1200, 675)], [mp4(7)]], [[mp4(3)], [mp4(9)]]):
            with self.subTest(len(formato)):
                self.setUp()
                self.com(*formato)
                fase, _, links = veredito(self.enviar())
                self.assertEqual((fase, len(links), len(self.falso.envios)), ("saiu", len(formato), 1))
                self.assertEqual(len(list((self.pasta / vps_postar.PROVAS).glob("*.png"))), len(formato))
                self.assertNotIn("SAIU", self.enviar())
                self.assertEqual(len(self.falso.envios), 1)

    def test_espera_o_x_preparar(self):
        self.com([mp4()])
        self.assertEqual(veredito(self.enviar("video_lento"))[0], "saiu")

    def test_barra_que_aparece_atrasada_e_esperada(self):
        self.com([mp4()])
        with (
            mock.patch.object(vps_video, "ESPERA_DO_PREPARO_MS", 30000),
            mock.patch.object(vps_tela, "ASSENTAR_MS", 2500),
        ):
            self.assertEqual(veredito(self.enviar("video_barra_tarde"))[0], "saiu")

    def test_com_a_barra_na_tela_na_hora_do_clique_nao_envia(self):
        self.com([mp4()])
        with mock.patch.object(vps_video, "PRONTO_SEGUIDO", 1), mock.patch.object(vps_tela, "ASSENTAR_MS", 2500):
            self.nada_saiu(self.enviar("video_barra_tarde"))

    def test_problema_antes_do_clique_nao_envia_nem_deixa_anotacao(self):
        self.com([mp4()])
        for falha in (
            "video_preso",
            "video_falhou",
            "video_falha_tarde",
            "video_vira_imagem",
            "video_cortado",
            "imagem_some",
        ):
            with self.subTest(falha):
                self.nada_saiu(self.enviar(falha))

    def test_no_ar_sem_o_video_certo_vira_duvida_guarda_o_link_e_nao_repete(self):
        for falha in ("video_some_no_ar", "video_cortado_no_ar"):
            with self.subTest(falha):
                self.setUp()
                self.com([mp4()])
                fim = self.enviar(falha)
                self.assertRegex(fim, "^DUVIDA: esta no ar, mas nao vi o video")
                self.assertIsNotNone(self.anotadas()[0]["link"])
                self.enviar()
                self.assertEqual(len(self.falso.envios), 1)

    def test_arquivo_errado_e_recusado_sem_abrir_o_x(self):
        ruins = (
            [mp4(), png(1200, 675)],
            [mp4(), mp4(5)],
            [mp4(0.2)],
            [mp4(141)],
            [mp4(codec=b"hvc1")],
            [b"\x00\x00\x00\x18ftypisomavc1"],
        )
        for anexos in ruins:
            with self.subTest(len(anexos)):
                self.com(anexos)
                self.nada_saiu(self.enviar())
        with mock.patch.object(vps_video, "MAIOR", 10):
            self.com([mp4()])
            self.nada_saiu(self.enviar())
        self.assertEqual(self.falso.abertas, [])

    def test_desligado_recusa_o_post_mas_deixa_ensaiar_sem_clicar(self):
        self.com([mp4()])
        (self.robo.casa / vps_video.ACEITA).unlink()
        self.nada_saiu(self.enviar())
        self.assertEqual(self.falso.abertas, [])
        self.assertIn("ENSAIO", vps_postar.ensaiar(self.robo, "a"))
        self.assertEqual((self.falso.envios, self.anotadas()), ([], []))


if __name__ == "__main__":
    unittest.main()
