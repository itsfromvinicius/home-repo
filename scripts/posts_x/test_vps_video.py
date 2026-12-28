import os
import struct
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from unittest import mock

from scripts.posts_x import destino, ffprobe_falso, revisar, vps_postar, vps_tela, vps_video
from scripts.posts_x.ffprobe_falso import IMAGEM, SOM, com_faixas
from scripts.posts_x.test_caminhos_e_checks import DoApp, png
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


class Regra(unittest.TestCase):
    def setUp(self):
        self.ffprobe = ffprobe_falso.instalar(self)
        temporaria = tempfile.TemporaryDirectory()
        self.addCleanup(temporaria.cleanup)
        self.pasta = Path(temporaria.name)

    def recusa(self, frase, filme):
        with self.assertRaisesRegex(revisar.Recusa, frase):
            revisar.guardar_video(self.pasta, filme)
        self.assertFalse((self.pasta / "revisar").exists())

    def test_guarda_o_que_o_envio_aceita(self):
        cheio = IMAGEM | {"pix_fmt": "yuvj420p", "avg_frame_rate": "60000/1001"}
        capa = {"codec_type": "video", "codec_name": "mjpeg", "disposition": {"attached_pic": 1}}
        dados = {"codec_type": "data"}
        for faixas in ([IMAGEM], [cheio, SOM], [IMAGEM | {"avg_frame_rate": "60/1"}], [IMAGEM, SOM, capa, dados]):
            with self.subTest(faixas):
                nome = revisar.guardar_video(self.pasta, com_faixas(mp4(), *faixas))
                self.assertTrue((self.pasta / "revisar/img" / nome).is_file())
        for largura, altura in ((960, 320), (320, 960)):
            with self.subTest(largura=largura, altura=altura):
                filme = com_faixas(mp4(), IMAGEM | {"width": largura, "height": altura}, SOM)
                self.assertTrue(revisar.guardar_video(self.pasta, filme))
        for segundos in (0.5, 140):
            self.assertTrue(revisar.guardar_video(self.pasta, mp4(segundos)))

    def test_recusa_ao_guardar_e_diz_o_motivo(self):
        ruins = (
            ("H264", [IMAGEM | {"codec_name": "hevc"}, SOM]),
            ("4:2:0", [IMAGEM | {"pix_fmt": "yuv444p"}, SOM]),
            ("1:3 a 3:1", [IMAGEM | {"width": 962, "height": 320}, SOM]),
            ("1:3 a 3:1", [IMAGEM | {"width": 320, "height": 962}, SOM]),
            ("60 quadros", [IMAGEM | {"avg_frame_rate": "61/1"}, SOM]),
            ("AAC LC", [IMAGEM, SOM | {"codec_name": "mp3"}]),
            ("AAC LC", [IMAGEM, SOM | {"profile": "HE-AAC"}]),
            ("não consegui ler", [IMAGEM | {"avg_frame_rate": "0/0"}, SOM]),
            ("não consegui ler", [SOM]),
            ("não consegui ler", []),
        )
        for frase, faixas in ruins:
            with self.subTest(frase, faixas=faixas):
                self.recusa(frase, com_faixas(mp4(), *faixas))
        for segundos in (0.49, 140.1):
            with self.subTest(segundos):
                self.recusa("meio segundo a 2 min 20 s", mp4(segundos))

    def test_o_limite_ao_guardar_e_o_do_envio(self):
        self.assertEqual(vps_video.MAIOR, 50 * 1024 * 1024)
        with mock.patch.object(vps_video, "MAIOR", len(mp4()) - 1):
            self.recusa("50 MB", mp4())
        with mock.patch.object(vps_video, "MAIOR", len(mp4())):
            self.assertTrue(revisar.guardar_video(self.pasta, mp4()))

    def test_sem_ffprobe_recusa_e_volta_quando_ele_chega(self):
        arquivo = self.pasta / "antigo.mp4"
        arquivo.write_bytes(mp4())
        with mock.patch.dict(os.environ, PATH=str(self.pasta)):
            self.recusa("falta o ffprobe", mp4())
            self.assertIn("falta o ffprobe", vps_video.defeito_do_arquivo(arquivo))
        self.assertEqual(vps_video.defeito_do_arquivo(arquivo), "")

    def test_ffprobe_preso_nao_libera(self):
        self.ffprobe.write_text("#!/bin/sh\nexec sleep 5\n", encoding="utf-8")
        with mock.patch.object(vps_video, "PRAZO_DA_LEITURA", 0.1):
            self.recusa("não consegui ler", mp4())

    def test_ffprobe_que_caiu_uma_vez_nao_condena_o_video(self):
        arquivo = self.pasta / "um.mp4"
        arquivo.write_bytes(mp4())
        queda = vps_video.subprocess.CalledProcessError(-9, "ffprobe")
        with mock.patch.object(vps_video.subprocess, "run", side_effect=queda):
            self.assertIn("não consegui ler", vps_video.defeito_do_arquivo(arquivo))
        self.assertEqual(vps_video.defeito_do_arquivo(arquivo), "")

    def test_o_arquivo_parado_e_lido_uma_vez_e_o_trocado_de_novo(self):
        arquivo = self.pasta / "um.mp4"
        arquivo.write_bytes(mp4())
        with mock.patch.object(vps_video.subprocess, "run", wraps=vps_video.subprocess.run) as rodou:
            for _ in range(3):
                self.assertEqual(vps_video.defeito_do_arquivo(arquivo), "")
            self.assertEqual(rodou.call_count, 1)
            arquivo.write_bytes(mp4(codec=b"hvc1") + b"mais")
            self.assertIn("H264", vps_video.defeito_do_arquivo(arquivo))


class JaGuardado(DoApp):
    def setUp(self):
        super().setUp()
        casa = self.pasta / "casa-vps"
        casa.mkdir()
        (casa / vps_video.ACEITA).write_text("video", encoding="utf-8")
        self.nome = revisar.guardar_video(self.pasta, mp4())

    def test_avisa_antes_do_sim_recusa_o_sim_e_nao_apaga(self):
        filme = com_faixas(mp4(), IMAGEM | {"pix_fmt": "yuv422p"})
        fora = self.pasta / "revisar/img" / f"{sha256(filme).hexdigest()[:12]}.mp4"
        fora.write_bytes(filme)
        na_resposta = {"imagem": "", "resposta": {"texto": "the clip", "imagem": fora.name}}
        for parte, onde in ((1, {"imagem": fora.name}), (2, na_resposta)):
            with self.subTest(parte):
                self.versao(**onde)
                check = self.check("imagem")
                self.assertEqual(check["frase"], f"Parte {parte}: o vídeo precisa ter cor YUV 4:2:0")
                self.assertTrue(check["bloqueia"])
                self.recusa("4:2:0", "aprovar")
                self.recusa("4:2:0", "agora", caminho="site")
                self.assertEqual(fora.read_bytes(), filme)

    def test_antigo_grande_demais_diz_o_tamanho(self):
        self.versao(imagem=self.nome)
        with mock.patch.object(vps_video, "MAIOR", 10):
            self.assertEqual(self.check("imagem")["frase"], "Parte 1: o vídeo passa de 50 MB")

    def test_o_teto_da_imagem_vale_para_a_imagem_e_nao_para_o_video(self):
        imagem = revisar.guardar_imagem(self.pasta, png(1200, 675))
        with mock.patch.object(revisar, "MAIOR_IMAGEM", 10):
            self.versao(imagem=imagem)
            self.assertEqual(self.check("imagem")["frase"], "A imagem da parte 1 não é a que foi guardada")
            self.versao(imagem=self.nome)
            self.assertTrue(self.check("imagem")["ok"])

    def test_dentro_dos_limites_segue_ate_o_sim(self):
        self.versao(imagem=self.nome)
        self.assertTrue(self.check("imagem")["ok"])
        self.pedir("aprovar")
        self.assertEqual(self.dados()["estado"], "aprovado")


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
