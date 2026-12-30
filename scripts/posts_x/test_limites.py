import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.posts_x import fila, item, limites, redes_falsas, test_redes
from scripts.video.conferir import base
from scripts.video.publicar import pacote

BOM = {"segundos": 30.0, "largura": 1080, "altura": 1920, "quadros": 30.0, "tamanho": 1000}


def do_video(rede, **mais):
    return " | ".join(limites.problemas_do_video(rede, limites.Video(**(BOM | mais))))


class Texto(unittest.TestCase):
    def confere(self, rede, cabe, passa):
        self.assertEqual(limites.problemas_do_texto(rede, cabe), [], rede)
        self.assertIn("limite", " ".join(limites.problemas_do_texto(rede, passa)), rede)

    def test_no_limite_passa_e_um_acima_nao(self):
        maiores = {"youtube": 5000, "facebook": 2200, "instagram": 2200, "tiktok": 2200, "linkedin": 3000}
        self.assertEqual(set(maiores), set(item.REDES))
        for rede, maior in maiores.items():
            self.confere(rede, "a" * maior, "a" * (maior + 1))

    def test_emoji_vale_dois_no_tiktok_e_um_no_instagram(self):
        self.confere("tiktok", "a" * 2198 + "😀", "a" * 2199 + "😀")
        self.confere("instagram", "é" * 2199 + "😀", "é" * 2200 + "😀")

    def test_acento_vale_dois_no_youtube(self):
        self.confere("youtube", "é" * 2500, "é" * 2500 + "a")

    def test_hashtags_e_marcacoes_do_instagram(self):
        for marca, cabe in (("#", 30), ("@", 20)):
            self.assertEqual(limites.problemas_do_texto("instagram", f"{marca}um " * cabe), [])
            self.assertIn(f"aceita {cabe}", limites.problemas_do_texto("instagram", f"{marca}um " * (cabe + 1))[0])
        self.assertEqual(limites.problemas_do_texto("instagram", "eu@example.com # 1 " * 40), [])


class Medidas(unittest.TestCase):
    def test_duracao_no_limite_e_fora_dele(self):
        for rede, menor, maior in (
            ("youtube", 1, 43200),
            ("facebook", 3, 90),
            ("instagram", 3, 900),
            ("linkedin", 3, 1800),
        ):
            for segundos in (menor, maior):
                self.assertEqual(do_video(rede, segundos=float(segundos)), "", rede)
            self.assertIn("aqui cabe", do_video(rede, segundos=maior + 0.1), rede)
        for rede in ("facebook", "instagram", "linkedin"):
            self.assertIn("aqui cabe", do_video(rede, segundos=2.9), rede)

    def test_pacote_pela_duracao_medida_e_pelos_lados(self):
        for segundos, largura, esperado in (
            (180, 720, True),
            (180, 1280, True),
            (180.01, 720, False),
            (1200, 720, False),
            (60, 1920, False),
        ):
            sonda = {"format": {"duration": str(segundos)}, "streams": [{"width": largura, "height": 1280}]}
            with mock.patch.object(base, "sondar", return_value=sonda):
                self.assertEqual(pacote.e_short(Path("v.mp4")), esperado)

    def test_tamanho_da_api_do_youtube(self):
        teto = 256 * 1024**3
        self.assertEqual(do_video("youtube", tamanho=teto), "")
        self.assertIn("256 GiB", do_video("youtube", tamanho=teto + 1))

    def test_tamanho_do_arquivo(self):
        for rede, megas in (("instagram", 300), ("linkedin", 500)):
            self.assertEqual(do_video(rede, tamanho=megas * limites.MEGA), "")
            self.assertIn("MB", do_video(rede, tamanho=megas * limites.MEGA + 1))

    def test_proporcao_e_quadros(self):
        deitado = {"largura": 1920, "altura": 1080}
        self.assertEqual(do_video("youtube", **deitado), "")
        self.assertEqual(do_video("youtube", largura=1080, altura=1080), "")
        self.assertEqual(do_video("facebook", **deitado), "")
        self.assertIn("estreito", do_video("facebook", largura=600, altura=1920))
        self.assertIn("540x960", do_video("facebook", largura=270, altura=480))
        self.assertIn("largo demais", do_video("facebook", largura=1960, altura=1080))
        self.assertEqual(do_video("facebook", largura=540, altura=960), "")
        self.assertIn("540x960", do_video("facebook", largura=539, altura=958))
        for quadros in (24000 / 1001, 60.0):
            self.assertEqual(do_video("facebook", quadros=quadros), "")
        for quadros in (23.9, 60.1):
            self.assertIn("quadros", do_video("facebook", quadros=quadros))

    def test_le_a_sonda_e_vira_o_video_do_celular(self):
        faixa = {
            "codec_type": "video",
            "width": 1920,
            "height": 1080,
            "avg_frame_rate": "30000/1001",
            "side_data_list": [{"rotation": -90}],
        }
        sonda = {"format": {"duration": "12.5"}, "streams": [faixa]}
        with mock.patch.object(base, "sondar", return_value=sonda):
            lido = limites.medir(Path(__file__))
        self.assertEqual((lido.segundos, lido.largura, lido.altura, round(lido.quadros, 2)), (12.5, 1080, 1920, 29.97))

    def test_video_quebrado_tem_aviso_simples(self):
        sem_imagem = {"format": {"duration": "3"}, "streams": []}
        for sonda in ({"side_effect": base.ErroDeConferencia("x")}, {"return_value": sem_imagem}):
            with mock.patch.object(base, "sondar", **sonda), self.assertRaisesRegex(ValueError, "quebrado"):
                limites.medir(Path(__file__))

    def test_sem_numpy_a_fila_abre_e_so_a_medida_avisa(self):
        codigo = (
            "import sys; sys.modules['numpy'] = None\n"
            "import scripts.posts_x.__main__\n"
            "from scripts.posts_x import limites\n"
            "try: limites.medir(None)\n"
            "except ValueError as erro: print(ascii(str(erro)))"
        )
        raiz = Path(__file__).parents[2]
        feito = subprocess.run([sys.executable, "-c", codigo], cwd=raiz, capture_output=True, text=True, check=False)
        self.assertEqual(feito.returncode, 0, feito.stderr)
        self.assertIn("falta o numpy", feito.stdout)

    def test_sem_ffprobe_a_culpa_nao_e_do_video(self):
        with (
            tempfile.TemporaryDirectory() as vazia,
            mock.patch.dict(os.environ, PATH=vazia),
            self.assertRaisesRegex(ValueError, "não achei o ffprobe"),
        ):
            limites.medir(Path(__file__))

    def test_mede_chamando_o_programa_ffprobe(self):
        faixa = {"codec_type": "video", "width": 1080, "height": 1920, "avg_frame_rate": "30/1"}
        with tempfile.TemporaryDirectory() as pasta:
            programa, filme = Path(pasta) / "ffprobe", Path(pasta) / "v.mp4"
            filme.write_bytes(b"12345")
            for segundos, achados in (("90.0", 0), ("90.1", 1)):
                sonda = json.dumps({"format": {"duration": segundos}, "streams": [faixa]})
                programa.write_text(f"#!{sys.executable} -IS\nprint({sonda!r})\n", encoding="utf-8")
                programa.chmod(0o700)
                with mock.patch.dict(os.environ, PATH=pasta):
                    lido = limites.medir(filme)
                self.assertEqual(lido, (float(segundos), 1080, 1920, 30.0, 5))
                self.assertEqual(len(limites.problemas_do_video("facebook", lido)), achados)


class NaFila(test_redes.ComRedes):
    def test_vinte_minutos_na_api_sem_marca_de_short(self):
        self.ligar("youtube")
        with redes_falsas.video_medido(segundos=1200):
            self.por("youtube")
        self.assertEqual(self.posts()["youtube"]["titulo"], "A sink")
        self.rodar()
        (recebido,) = self.tubo.videos.values()
        self.assertEqual(recebido["snippet"]["title"], "A sink")
        self.assertEqual(recebido["bytes"], test_redes.VIDEO)
        self.assertEqual(self.no_ar("youtube"), [test_redes.TEXTO["texto"]])

    def test_recusa_antes_de_guardar_o_anexo_inteiro(self):
        with mock.patch.object(pacote, "MAXIMO_DO_YOUTUBE", 10), self.assertRaisesRegex(ValueError, "256 GiB"):
            self.por("youtube")
        self.assertEqual(list((self.pasta / "anexos").iterdir()), [])
        with self.assertRaisesRegex(ValueError, "mp4"):
            self.por("youtube", video=b"invalido")

    def test_so_youtube_nao_herda_o_teto_do_x(self):
        with mock.patch.object(fila, "MAIOR_VIDEO", 10):
            with self.assertRaisesRegex(ValueError, "512 MB"):
                self.por("facebook")
            self.por("youtube", sim=False)

    def test_marca_so_para_quadrado_ou_vertical_ate_tres_minutos(self):
        for segundos, largura, titulo in ((180, 1080, "A sink #Shorts"), (180.01, 720, "A sink"), (60, 1920, "A sink")):
            with redes_falsas.video_medido(segundos=segundos, largura=largura, altura=1080):
                self.por("youtube", video=test_redes.VIDEO + bytes(largura), sim=False)
            self.assertEqual(self.posts()["youtube"]["titulo"], titulo)

    def test_o_que_nao_cabe_nem_entra_na_fila(self):
        with (
            redes_falsas.video_medido(segundos=120.0),
            self.assertRaisesRegex(ValueError, "facebook: o vídeo tem 120.0 s"),
        ):
            self.por("youtube", "facebook")
        self.assertEqual(fila.ler(self.pasta)["posts"], [])

    def test_texto_do_tiktok_reprovado_antes_do_sim(self):
        with self.assertRaisesRegex(ValueError, "tiktok: o texto tem 2201"):
            self.por("tiktok", escrito={"texto": "a" * 2199 + "😀"}, sim=False)
        self.assertEqual(fila.ler(self.pasta)["posts"], [])

    def test_tiktok_sem_teto_de_duracao_e_uma_sonda_por_corte(self):
        self.assertEqual(do_video("tiktok", segundos=3600.0), "")
        with redes_falsas.video_medido(segundos=120.0) as medir:
            self.por("youtube", "tiktok", sim=False)
        medir.assert_called_once()
        self.assertEqual(set(self.posts()), {"youtube", "tiktok"})


if __name__ == "__main__":
    unittest.main()
