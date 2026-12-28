import unittest

from scripts.posts_x import vps_tela, vps_vigia
from scripts.posts_x.test_site import navegador_existe
from scripts.posts_x.test_vps import navegador

LIMITE = "You have reached the daily limit for sending posts."
PISCAR = """async mudar => {
  const aviso = document.querySelector('#aviso')
  new Function('aviso', mudar)(aviso)
  await null
  aviso.remove()
}"""
QUADRO = "html => { const q = document.createElement('iframe'); q.srcdoc = html; document.body.append(q) }"
ESCONDER = "sim => { document.querySelector('#aviso').hidden = sim }"


def vigiar(pagina):
    return vps_vigia.vigiar(pagina, vps_tela.LIMITE_DO_X, vps_tela.FORA_DO_AVISO)


@unittest.skipUnless(navegador_existe(), "sem Chromium nem Playwright neste ambiente")
class Vigia(unittest.TestCase):
    def setUp(self):
        aberto = navegador()
        self.pagina = aberto.__enter__()
        self.addCleanup(aberto.__exit__, None, None, None)

    def vistos(self, corpo, mudar):
        pagina = self.pagina.context.browser.new_page()
        pagina.set_content(corpo)
        vistos = vigiar(pagina)
        pagina.evaluate(PISCAR, mudar)
        pagina.wait_for_timeout(50)
        return len(vistos)

    def test_aviso_novo_que_some_no_mesmo_instante_e_visto_uma_vez(self):
        for corpo, mudar in (
            ("<p id=aviso></p>", f"aviso.innerHTML = '{LIMITE}'"),
            ("<p id=aviso></p>", "aviso.innerHTML = 'You have reached\\n <b>the daily</b> limit'"),
            ("<p id=aviso></p>", "aviso.innerHTML = 'Você atingiu o número máximo do limite'"),
            ("<p id=aviso>Sending</p>", f"aviso.firstChild.data = '{LIMITE}'"),
            ("<p id=aviso></p>", f"aviso.innerHTML = '{LIMITE.upper()}'"),
            (f"<p id=aviso hidden>{LIMITE}</p>", "aviso.hidden = false"),
        ):
            with self.subTest(mudar):
                self.assertEqual(self.vistos(corpo, mudar), 1)

    def test_aviso_de_antes_do_clique_ou_fora_da_tela_nao_conta(self):
        for corpo, mudar in (
            (f"<p id=aviso>{LIMITE}</p>", "document.body.append('Sending')"),
            ("<p id=aviso hidden></p>", f"aviso.innerHTML = '{LIMITE}'"),
            ("<article><p id=aviso></p></article>", f"aviso.innerHTML = '{LIMITE}'"),
        ):
            with self.subTest(mudar):
                self.assertEqual(self.vistos(corpo, mudar), 0)

    def test_aviso_antigo_que_some_e_volta_conta(self):
        self.pagina.set_content(f"<p id=aviso>{LIMITE}</p>")
        vistos = vigiar(self.pagina)
        self.pagina.evaluate(ESCONDER, True)
        self.pagina.evaluate(ESCONDER, False)
        self.pagina.wait_for_timeout(50)
        self.assertEqual(len(vistos), 1)

    def test_aviso_que_fica_enquanto_a_tela_muda_e_contado_uma_vez(self):
        self.pagina.set_content("<p>x</p>")
        vistos = vigiar(self.pagina)
        for escrito in (LIMITE, "Sending"):
            self.pagina.evaluate("escrito => document.body.append(escrito)", escrito)
        self.pagina.wait_for_timeout(50)
        self.assertEqual(len(vistos), 1)

    def test_texto_de_um_quadro_de_fora_nao_conta(self):
        self.pagina.set_content("<p>x</p>")
        vistos = vigiar(self.pagina)
        self.pagina.evaluate(QUADRO, f"<p id=aviso></p><script>aviso.textContent = '{LIMITE}'</script>")
        self.pagina.frame_locator("iframe").get_by_text(LIMITE).wait_for()
        self.pagina.wait_for_timeout(50)
        self.assertEqual(vistos, [])


if __name__ == "__main__":
    unittest.main()
