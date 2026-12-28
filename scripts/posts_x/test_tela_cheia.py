import unittest

from scripts.posts_x import revisar
from scripts.posts_x.test_tela_pagina import CELULAR, Tela, desenho
from scripts.posts_x.test_video_na_tela import FILME

LONGO = "\n\n".join(f"Line {n} about my agents and their folders." for n in range(1, 14))
CAIXA = """() => {
  const i = document.querySelector('#folha .rolo img, #folha .rolo video').getBoundingClientRect(), r = document.querySelector('#folha .rolo').getBoundingClientRect();
  return { largura: i.width, dentro: i.left >= r.left - 1 && i.right <= r.right + 1 && i.top >= r.top - 1 && i.bottom <= r.bottom + 1,
    tela: r.width === innerWidth, sobra: document.documentElement.scrollWidth - innerWidth };
}"""
PINCA = """abre => {
  const alvo = document.querySelector('#folha .rolo img'), r = alvo.getBoundingClientRect(), y = r.top + r.height / 2, x = r.left + r.width / 2;
  const manda = (nome, d) => {
    const e = new Event(nome, { bubbles: true, cancelable: true });
    Object.defineProperty(e, 'touches', { value: d ? [{ clientX: x - d, clientY: y }, { clientX: x + d, clientY: y }] : [] });
    alvo.dispatchEvent(e);
    return e.defaultPrevented;
  };
  manda('touchstart', 40); const segurou = manda('touchmove', 40 * abre); manda('touchend', 0);
  return segurou;
}"""
PRONTA = """() => {
  const i = document.querySelector('#folha .rolo img');
  return i.complete && i.naturalWidth > 0 && i.getBoundingClientRect().width > 0;
}"""
TROCAR_FONTE = """([fonte, atraso]) => new MutationObserver((_, vigia) => {
  const i = document.querySelector('#folha .rolo img');
  if (!i) return;
  vigia.disconnect();
  const certa = i.getAttribute('src');
  if (fonte) i.setAttribute('src', fonte); else i.removeAttribute('src');
  if (atraso) setTimeout(() => i.setAttribute('src', certa), atraso);
}).observe(document.querySelector('#folha'), { childList: true, subtree: true })"""


class Cheia(Tela):
    def setUp(self):
        super().setUp()
        self.lembrar("api")
        self.versao(texto=LONGO)

    def ampliar(self):
        self.pagina.locator('.papel [data-a="ampliar"]').first.click()
        self.pagina.wait_for_selector("#folha[open] .rolo")
        if self.pagina.locator("#folha .rolo img").count():
            self.esperar_imagem()

    def esperar_imagem(self):
        from playwright.sync_api import TimeoutError as PrazoEstourado

        try:
            self.pagina.wait_for_function(PRONTA)
        except PrazoEstourado:
            fonte = self.pagina.get_attribute("#folha .rolo img", "src")
            self.fail(f"a imagem da tela cheia não carregou no prazo: src={fonte!r}")

    def fechou(self):
        self.pagina.wait_for_function("!document.querySelector('#folha').open")

    def lugar(self):
        return self.pagina.evaluate(
            "() => { const p = document.querySelector('.papel'); return [p.dataset.rola, Math.round(p.scrollTop)]; }"
        )

    def largura(self):
        return self.pagina.evaluate(CAIXA)["largura"]

    def no_segundo(self):
        self.abrir()
        self.tocar("andar", '[data-passo="1"]')
        self.pagina.wait_for_function("document.querySelector('.papel').dataset.rola !== 'a'")
        self.tocar("andar", '[data-passo="-1"]')
        self.pagina.wait_for_function(
            "document.querySelector('.papel').scrollHeight > document.querySelector('.papel').clientHeight"
        )
        self.pagina.wait_for_function(
            "(i => i?.complete && i.naturalWidth > 0)(document.querySelector('.papel[data-rola=\"a\"] .anotavel img'))"
        )
        self.pagina.locator(".papel .anotavel").first.scroll_into_view_if_needed()
        return self.lugar()


class NoCelular(Cheia):
    APARELHO = CELULAR

    def test_abre_inteira_e_fecha_de_tres_jeitos_no_mesmo_lugar(self):
        antes = self.no_segundo()
        self.assertGreater(antes[1], 0)
        jeitos = (
            lambda: self.pagina.click("#folha .quadro"),
            lambda: self.pagina.click('#folha .barra-cheia [data-a="fechar"]'),
            lambda: self.pagina.keyboard.press("Escape"),
            lambda: self.pagina.locator("#folha .rolo").click(position={"x": 5, "y": 5}),
        )
        for fechar in jeitos:
            self.ampliar()
            medida = self.pagina.evaluate(CAIXA)
            self.assertEqual((medida["dentro"], medida["tela"], medida["sobra"]), (True, True, 0))
            self.foto("60-imagem-cheia")
            fechar()
            self.fechou()
            self.assertEqual(self.lugar(), antes)

    def test_zoom_por_botao_dois_toques_e_pinca(self):
        self.no_segundo()
        self.ampliar()
        inteira = self.largura()
        self.tocar("zoomCheia", '[aria-label="Aumentar"]')
        self.assertAlmostEqual(self.largura(), inteira * 1.5, delta=1)
        self.tocar("zoomCheia", '[aria-label="Diminuir"]')
        self.tocar("zoomCheia", '[aria-label="Diminuir"]')
        self.assertAlmostEqual(self.largura(), inteira, delta=1)
        self.pagina.dblclick("#folha .quadro")
        self.assertAlmostEqual(self.largura(), inteira * 2.5, delta=1)
        self.pagina.wait_for_timeout(400)
        self.assertTrue(self.pagina.evaluate("document.querySelector('#folha').open"))
        self.foto("61-imagem-com-zoom")
        self.pagina.dblclick("#folha .quadro")
        self.assertAlmostEqual(self.largura(), inteira, delta=1)
        self.assertTrue(self.pagina.evaluate(PINCA, 2))
        self.assertAlmostEqual(self.largura(), inteira * 2, delta=1)
        self.pagina.keyboard.press("Escape")
        self.fechou()
        self.ampliar()
        self.assertAlmostEqual(self.largura(), inteira, delta=1)

    def test_toque_na_imagem_e_logo_num_botao_nao_fecha(self):
        self.no_segundo()
        for botao in ('[aria-label="Aumentar"]', '[data-a="anotarNaCheia"]'):
            with self.subTest(botao):
                self.ampliar()
                self.pagina.evaluate(
                    "b => { document.querySelector('#folha .quadro').dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 1 })); document.querySelector(`#folha ${b}`).click(); }",
                    botao,
                )
                self.pagina.wait_for_timeout(450)
                self.assertTrue(self.pagina.evaluate("document.querySelector('#folha').open"))
                self.pagina.keyboard.press("Escape")
                self.fechou()

    def test_imagem_em_pe_cabe_inteira(self):
        self.versao(imagem=revisar.guardar_imagem(self.pasta, desenho((10, 200, 90), 600, 1800)))
        self.abrir()
        self.ampliar()
        self.assertTrue(self.pagina.evaluate(CAIXA)["dentro"])
        self.foto("62-imagem-em-pe")

    def test_anotar_com_zoom_marca_o_ponto_certo_e_voltar_volta_a_imagem(self):
        self.no_segundo()
        self.ampliar()
        self.tocar("anotarNaCheia")
        self.foto("63-anotar-na-cheia")
        self.pagina.click("#folha .quadro")
        self.pagina.wait_for_selector("#escrever")
        self.tocar("voltar")
        self.pagina.wait_for_selector("#folha .rolo")
        self.esperar_imagem()
        for _ in range(2):
            self.tocar("zoomCheia", '[aria-label="Aumentar"]')
        alvo = self.pagina.evaluate("""() => { const i = document.querySelector('#folha .rolo img').getBoundingClientRect();
          return [Math.round((innerWidth / 2 - i.left) / i.width * 100), Math.round((300 - i.top) / i.height * 100)]; }""")
        self.pagina.mouse.click(self.APARELHO["viewport"]["width"] / 2, 300)
        self.pagina.fill("#escrever textarea", "muda aqui")
        self.pagina.click("#escrever button")
        self.fechou()
        self.tocar("mandarNotas")
        self.aviso("1 nota indo para o escritor")
        nota = revisar.ler(self.pasta)["posts"][0]["comentarios"][-1]
        self.assertTrue(abs(nota["x"] - alvo[0]) <= 1 and abs(nota["y"] - alvo[1]) <= 1, (nota["x"], nota["y"], alvo))

    def test_video_abre_inteiro_com_controles_e_para_ao_fechar(self):
        self.versao(texto=LONGO, imagem=revisar.guardar_video(self.pasta, FILME))
        self.abrir()
        self.pagina.locator(".papel .ver-cheia").scroll_into_view_if_needed()
        antes = self.lugar()
        self.foto("64-video-na-fila")
        self.ampliar()
        filme = self.pagina.locator("#folha .rolo video")
        self.assertIsNotNone(filme.get_attribute("controls"))
        self.assertEqual(self.pagina.locator('#folha [data-a="anotarNaCheia"]').count(), 0)
        self.assertTrue(self.pagina.evaluate(CAIXA)["dentro"])
        inteira = self.largura()
        self.tocar("zoomCheia", '[aria-label="Aumentar"]')
        self.assertAlmostEqual(self.largura(), inteira * 1.5, delta=1)
        self.foto("65-video-cheio")
        self.pagina.keyboard.press("Escape")
        self.fechou()
        self.assertTrue(filme.evaluate("v => v.paused"))
        self.assertEqual(self.lugar(), antes)


class ImagemDaCheia(Cheia):
    def test_ampliar_espera_a_imagem_que_demora(self):
        self.abrir()
        self.pagina.evaluate(TROCAR_FONTE, [None, 500])
        self.ampliar()
        self.assertTrue(self.pagina.evaluate(PRONTA))

    def test_imagem_que_nunca_carrega_falha_com_erro_claro(self):
        self.abrir()
        self.pagina.set_default_timeout(2000)
        for caso, fonte in (("sem fonte", None), ("endereço que não existe", "nao-existe.png")):
            with self.subTest(caso):
                self.pagina.evaluate(TROCAR_FONTE, [fonte, 0])
                with self.assertRaisesRegex(AssertionError, "a imagem da tela cheia não carregou no prazo"):
                    self.ampliar()
                self.pagina.keyboard.press("Escape")
                self.fechou()

    def test_imagem_carregada_e_sem_tamanho_tambem_falha(self):
        self.abrir()
        self.pagina.set_default_timeout(2000)
        self.pagina.evaluate(
            "new MutationObserver(() => document.querySelector('#folha .rolo img')?.style.setProperty('display', 'none')).observe(document.querySelector('#folha'), { childList: true, subtree: true })"
        )
        with self.assertRaisesRegex(AssertionError, "a imagem da tela cheia não carregou no prazo"):
            self.ampliar()


class NoDedo(Cheia):
    APARELHO = CELULAR

    def test_no_dedo_dois_toques_dao_zoom_e_um_toque_fecha(self):
        self.no_segundo()
        self.ampliar()
        inteira = self.largura()
        caixa = self.pagina.locator("#folha .quadro").bounding_box()
        meio = (caixa["x"] + caixa["width"] / 2, caixa["y"] + caixa["height"] / 2)
        self.pagina.touchscreen.tap(*meio)
        self.pagina.touchscreen.tap(*meio)
        self.pagina.wait_for_timeout(450)
        self.assertTrue(self.pagina.evaluate("document.querySelector('#folha').open"))
        self.assertAlmostEqual(self.largura(), inteira * 2.5, delta=1)
        self.pagina.touchscreen.tap(*meio)
        self.fechou()


class NoPC(NoCelular):
    APARELHO = {"viewport": {"width": 1440, "height": 900}}

    def no_segundo(self):
        self.pagina.set_viewport_size({"width": 1440, "height": 620})
        return super().no_segundo()

    def test_arrastar_com_o_mouse_anda_e_nao_fecha(self):
        self.no_segundo()
        self.ampliar()
        for _ in range(3):
            self.tocar("zoomCheia", '[aria-label="Aumentar"]')
        rolou = "document.querySelector('#folha .rolo').scrollLeft"
        antes = self.pagina.evaluate(rolou)
        self.pagina.mouse.move(700, 250)
        self.pagina.mouse.down()
        self.pagina.mouse.move(500, 250, steps=5)
        self.pagina.mouse.up()
        self.pagina.wait_for_timeout(400)
        self.assertAlmostEqual(self.pagina.evaluate(rolou) - antes, 200, delta=8)
        self.assertTrue(self.pagina.evaluate("document.querySelector('#folha').open"))


if __name__ == "__main__":
    unittest.main()
