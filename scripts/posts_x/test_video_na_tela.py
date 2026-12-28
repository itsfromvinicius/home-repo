import threading
import unittest
import urllib.error
import urllib.request
from datetime import timedelta
from pathlib import Path

from scripts.posts_x import app, fila, marcar, marcas_do_robo, revisar
from scripts.posts_x.test_caminhos_e_checks import DoApp
from scripts.posts_x.test_tela_pagina import CELULAR, Tela
from scripts.posts_x.test_vps import mp4

FILME = mp4()
SO_PARA_VER = "só para ver"
PC_GRANDE = {"viewport": {"width": 1440, "height": 900}}


class ComVideo(DoApp):
    def setUp(self):
        super().setUp()
        self.nome = revisar.guardar_video(self.pasta, FILME)
        (self.pasta / "LIGADO-api").touch()

    def amanha(self):
        return {"dia": f"{marcar.agora_no_fuso(self.pasta) + timedelta(days=1):%Y-%m-%d}", "hora": "12:00"}

    def agenda(self):
        arquivos = (self.pasta / "fila.json", self.pasta / marcas_do_robo.ESTADO)
        return [a.read_bytes() if a.exists() else None for a in arquivos]

    def nada_sai(self, acao, **mais):
        antes = self.agenda()
        self.recusa(SO_PARA_VER, acao, **mais)
        self.assertEqual(self.agenda(), antes)


class NenhumCaminhoLevaOVideo(ComVideo):
    def setUp(self):
        super().setUp()
        self.versao(imagem=self.nome)

    def test_agendar_por_api(self):
        self.nada_sai("agendar", caminho="api", **self.amanha())

    def test_agora_por_api(self):
        self.nada_sai("agora", caminho="api")

    def test_agendar_pelo_robo(self):
        self.nada_sai("agendar", caminho="site", **self.amanha())

    def test_agora_pelo_robo(self):
        self.nada_sai("agora", caminho="site")

    def test_agendar_sem_caminho(self):
        self.nada_sai("agendar", selo="", **self.amanha())

    def test_agora_sem_caminho(self):
        self.nada_sai("agora", selo="")

    def test_a_mao(self):
        self.nada_sai("mao")

    def test_aprovar(self):
        dados = revisar.ler(self.pasta)
        dados["posts"][0]["estado"] = "para revisar"
        revisar.gravar(self.pasta, dados)
        self.nada_sai("aprovar")
        self.assertEqual(self.dados()["estado"], "para revisar")

    def test_o_botao_ja_nasce_barrado(self):
        check = self.check("imagem")
        self.assertEqual((check["frase"], check["bloqueia"]), ("Vídeo: só para ver por enquanto", True))

    def test_video_trocado_no_disco_e_dito(self):
        (self.pasta / "revisar/img" / self.nome).write_bytes(FILME + b"outro")
        self.assertEqual(self.check("imagem")["frase"], "O vídeo da parte 1 não é o que foi guardado")


class VideoSoNaResposta(ComVideo):
    def test_nenhum_caminho_leva(self):
        self.versao(resposta={"texto": "and the reply brings the clip", "imagem": self.nome})
        for acao, mais in (
            ("agora", {"selo": ""}),
            ("agendar", {"selo": "", **self.amanha()}),
            ("aprovar", {}),
            ("mao", {}),
        ):
            with self.subTest(acao):
                self.nada_sai(acao, **mais)
        for caminho in ("api", "site"):
            with self.subTest(caminho):
                self.nada_sai("agora", caminho=caminho)


class ComPngSegueComoAntes(DoApp):
    def test_marca_e_sai(self):
        self.versao(imagem=revisar.guardar_imagem(self.pasta, b"\x89PNG inventado"))
        self.marcar_para("a", 24)
        self.assertEqual(marcar.agenda_de(fila.ler(self.pasta), "a")["estado"], "marcado")
        self.pedir("tirar")
        self.pedir("agora", caminho="api")
        self.assertTrue(self.enviados())


class Guardar(ComVideo):
    def test_so_mp4_dentro_do_limite_e_nome_pelo_conteudo(self):
        self.assertRegex(self.nome, r"^[0-9a-f]{12}\.mp4$")
        self.assertEqual((self.pasta / "revisar/img" / self.nome).read_bytes(), FILME)
        with self.assertRaisesRegex(revisar.Recusa, "MP4"):
            revisar.guardar_video(self.pasta, b"\x89PNG isto nao e video")

    def test_a_pagina_deixa_o_video_do_proprio_app_tocar(self):
        for script in (None, "https://barra.exemplo/b.js"):
            self.assertIn("media-src 'self'", app._politica("default-src 'none'; style-src 'none'", script))


class Entrega(ComVideo):
    def setUp(self):
        super().setUp()
        servidor = app.servidor(self.pasta, 0, Path(app.__file__).with_name("telas"), None)
        threading.Thread(target=servidor.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.shutdown)
        self.casa = f"http://127.0.0.1:{servidor.server_port}/app/img/"

    def baixar(self, nome, trecho=None):
        pedido = urllib.request.Request(self.casa + nome, headers={"Range": trecho} if trecho else {})
        with urllib.request.urlopen(pedido, timeout=10) as resposta:
            return resposta.status, resposta.headers, resposta.read()

    def test_inteiro_e_em_pedacos(self):
        codigo, cabecalhos, corpo = self.baixar(self.nome)
        self.assertEqual((codigo, cabecalhos["Content-Type"], corpo), (200, "video/mp4", FILME))
        codigo, cabecalhos, corpo = self.baixar(self.nome, "bytes=0-1")
        self.assertEqual((codigo, cabecalhos["Content-Range"], corpo), (206, f"bytes 0-1/{len(FILME)}", FILME[:2]))

    def test_alem_do_fim_e_nome_invalido(self):
        for nome, trecho, codigo in ((self.nome, "bytes=9999-", 416), ("filme.mp4", None, 404)):
            with self.subTest(nome), self.assertRaises(urllib.error.HTTPError) as erro:
                self.baixar(nome, trecho)
            self.assertEqual(erro.exception.code, codigo)


class NoCelular(Tela):
    APARELHO = CELULAR

    def setUp(self):
        super().setUp()
        self.lembrar("api")
        dados = revisar.ler(self.pasta)
        dados["posts"][0]["versoes"][-1]["imagem"] = revisar.guardar_video(self.pasta, FILME)
        revisar.gravar(self.pasta, dados)

    def test_ve_o_video_nao_marca_e_anota_no_texto(self):
        self.abrir()
        self.tocar("focar", '[data-id="a"]') if self.pagina.locator('.proximos [data-id="a"]').is_visible() else None
        video = self.pagina.locator(".papel video.filme")
        video.wait_for()
        self.assertTrue(video.get_attribute("src").split("?")[0].endswith(".mp4"))
        self.assertIsNotNone(video.get_attribute("playsinline"))
        for acao in ("marcar", "agora"):
            self.assertTrue(self.pagina.locator(f'.mesa [data-a="{acao}"]').first.is_disabled(), acao)
        self.ve(".mesa", "Vídeo: só para ver por enquanto")
        self.assertEqual(self.pagina.locator('img[src*=".mp4"], .anotavel video').count(), 0)
        self.cabe("50-video")
        self.pagina.evaluate("window.filme = document.querySelector('.papel video')")
        self.pagina.locator(".papel .linha").first.click()
        self.pagina.fill("#escrever textarea", "corta o começo")
        self.pagina.click("#escrever button")
        self.ve(".papel .bilhete", "corta o começo")
        self.assertTrue(self.pagina.evaluate("window.filme === document.querySelector('.papel video')"))

    def test_a_lista_e_a_escolha_de_midia_mostram_a_capa(self):
        dados = revisar.ler(self.pasta)
        post = dados["posts"][0]
        filme = post["versoes"][-1]["imagem"]
        post["opcoes"]["imagens"] = [filme, dados["posts"][1]["versoes"][-1]["imagem"]]
        revisar.gravar(self.pasta, dados)
        self.abrir()
        capa = self.pagina.locator('.proximos [data-id="a"] video.mini')
        self.assertEqual(self.pagina.locator('.proximos [data-id="b"] img.mini').count(), 1)
        self.e_capa(capa, filme)
        if capa.is_visible():
            capa.click(force=True)
        self.pagina.locator(".papel video.filme").wait_for()
        capa.evaluate("video => { window.capa = video; }")
        self.tocar("mudar")
        self.tocar("editar")
        self.e_capa(self.pagina.locator("#folha .imagens video"), filme)
        self.assertEqual(self.pagina.locator("#folha .imagens img").count(), 1)
        self.foto("51-escolha-de-midia")
        self.tocar("usarImagem", '[data-nome=""]')
        self.pagina.locator("#folha .imagens video").click(force=True)
        self.assertEqual(self.pagina.locator(f'#folha [data-nome="{filme}"]').get_attribute("aria-pressed"), "true")
        for _ in range(2):
            self.pagina.click("#folha .fechar")
        self.pagina.locator(".papel .linha").first.click()
        self.pagina.fill("#escrever textarea", "corta o começo")
        self.pagina.click("#escrever button")
        self.ve(".papel .bilhete", "corta o começo")
        self.assertTrue(capa.evaluate("video => video === window.capa"))

    def e_capa(self, video, nome):
        self.assertEqual(video.count(), 1)
        self.assertIn(f"img/{nome}", video.get_attribute("src"))
        self.assertEqual(video.get_attribute("preload"), "metadata")
        self.assertIsNotNone(video.get_attribute("muted"))
        self.assertIsNone(video.get_attribute("controls"))


class NoPc(NoCelular):
    APARELHO = PC_GRANDE


if __name__ == "__main__":
    unittest.main()
