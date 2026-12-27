import contextlib
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from scripts.robo_facebook import pedido, postar, tela
from scripts.robo_facebook.falso import FacebookFalso
from scripts.robo_facebook.test_envio import Base


def navegador_existe():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return False
    with sync_playwright() as pw:
        return Path(pw.chromium.executable_path).exists()


@contextlib.contextmanager
def navegador(_):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        aberto = pw.chromium.launch()
        pagina = aberto.new_page()
        pagina.set_default_timeout(3000)
        yield pagina
        aberto.close()


def midia(arquivo):
    fonte = "color=c=blue:s=320x240:d=1"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            fonte,
            *([] if arquivo.suffix == ".mp4" else ["-frames:v", "1"]),
            str(arquivo),
        ],
        check=True,
    )


@unittest.skipUnless(navegador_existe(), "sem Chromium nem Playwright neste ambiente")
class NaPaginaFalsa(Base):
    def setUp(self):
        super().setUp()
        self.falso = FacebookFalso()
        self.addCleanup(self.falso.fechar)
        self.robo = postar.Robo(self.casa, navegador, self.falso.base, self.avisos.append)
        remendo = mock.patch.multiple(
            tela, ASSENTAR_MS=50, ESPERA_DO_ANEXO_S=3, ESPERA_DO_POST_S=2, PRAZO_DO_CLIQUE_MS=1000
        )
        remendo.start()
        self.addCleanup(remendo.stop)

    def enviar(self, falha="", nome="a"):
        self.falso.falha = falha
        return postar.enviar(self.robo, nome, self.selo(nome))

    def recomecar(self):
        self.falso.envios.clear()
        for arquivo in (self.casa / postar.PARADO, *(self.casa / "tentativas").glob("*.json")):
            arquivo.unlink(missing_ok=True)

    def test_cada_formato_e_publico_sai_uma_vez_com_prints(self):
        for nome in ("1.png", "2.png", "3.png", "v.mp4"):
            midia(self.casa / "posts" / nome)
        formatos = (
            ([], pedido.SO_EU, "Only me"),
            (["1.png"], pedido.AMIGOS, "Friends"),
            (["1.png", "2.png", "3.png"], pedido.SO_EU, "Only me"),
            (["v.mp4"], pedido.TODOS, "Public"),
        )
        for n, (anexos, publico, visto) in enumerate(formatos):
            with self.subTest(anexos):
                texto = f"Post {n}\n\nsecond line, não é? 🧪"
                self.escrever(f"p{n}", texto=texto, publico=publico, anexos=anexos)
                self.assertRegex(self.enviar(nome=f"p{n}"), r"^SAIU: http\S+/posts/pfbid")
                envio = self.falso.envios[-1]
                self.assertEqual(
                    (pedido.normal(envio["texto"]), envio["publico"], envio["anexos"]), (texto, visto, anexos)
                )
                self.assertEqual(len(list(self.casa.glob(f"prints/*-p{n}/*.png"))), 2)
        self.assertEqual(len(self.falso.envios), len(formatos))

    def test_tela_errada_antes_do_clique_nao_publica(self):
        midia(self.casa / "posts" / "1.png")
        self.escrever(anexos=["1.png"])
        for falha in ("texto", "rascunho", "publico", "anexo_some", "coberto"):
            with self.subTest(falha):
                self.assertTrue(self.enviar(falha).startswith("NÃO SAIU:"))
                self.assertEqual((self.falso.envios, (self.casa / postar.PARADO).exists()), ([], False))

    def test_aviso_do_facebook_para_o_robo(self):
        for falha in (
            "login",
            "checkpoint",
            "outra_conta",
            "outro_autor",
            "bloqueado",
            "captcha",
            "senha",
            "outra_janela",
        ):
            with self.subTest(falha):
                self.recomecar()
                self.assertTrue(self.enviar(falha).startswith("NÃO SAIU:"))
                self.assertEqual((self.falso.envios, (self.casa / postar.PARADO).exists()), ([], True))

    def test_sem_confirmacao_depois_do_clique_vira_nao_sei(self):
        for falha in ("perdido", "presa", "aviso_depois", "publico_no_ar"):
            with self.subTest(falha):
                self.recomecar()
                self.falso.no_ar.clear()
                self.assertTrue(self.enviar(falha).startswith("NÃO SEI:"))
                self.enviar()
                self.assertEqual(len(self.falso.envios), 1)
                self.assertEqual((self.casa / postar.PARADO).exists(), falha == "aviso_depois")

    def test_texto_que_ja_esta_no_perfil_nao_sai_de_novo(self):
        self.enviar()
        self.recomecar()
        self.assertIn("já há no perfil", self.enviar())
        self.assertEqual(self.falso.envios, [])

    def test_ensaio_monta_e_nao_publica(self):
        self.assertTrue(postar.ensaiar(self.robo, "a").startswith("ENSAIO:"))
        self.assertEqual(self.falso.envios, [])

    def test_so_abre_o_proprio_perfil_e_o_proprio_post(self):
        self.enviar()
        self.assertEqual(set(self.falso.abertas) - {"/favicon.ico"}, {"/me", "/profile.php", "/me.test/posts/pfbid1"})


if __name__ == "__main__":
    unittest.main()
