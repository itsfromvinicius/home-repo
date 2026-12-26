import copy
import io
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

from scripts.imagem_post import conferir

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

DADOS = {
    "tipo": "cedulas",
    "titulo": ["My blind vote on 4 AI scripts"],
    "medida": "One ballot per topic, AI names hidden",
    "item": "Topic",
    "opcoes": ["AI 1", "AI 2", "AI 3", "AI 4"],
    "votos": [0, 0, 2, 2, 2, 2, 0, 2, 2, 0, 0],
    "nulo": "skipped",
    "placar": ["of 11 topics", "went to AI 2"],
    "rodape": {"fonte": "My own votes", "data": "Dec 24 2026", "ressalva": "Each AI kept its number on every topic."},
}
VERDE, VERMELHO, CREME = "#00965a", "#dc2626", "#fff3c4"


def png(tamanho=(1080, 1350), fundo="white", cores=(VERDE,)):
    imagem = Image.new("RGB", tamanho, fundo)
    for i, cor in enumerate(cores):
        ImageDraw.Draw(imagem).rectangle((100, 100 + 200 * i, 400, 200 + 200 * i), fill=cor)
    saida = io.BytesIO()
    imagem.save(saida, "PNG")
    return saida.getvalue()


def medida(linhas=1, px=28, **troca):
    texto = {"texto": "Topic 1", "px": px, "rodape": False, "fora": False, "caixa": (0, 0, 90, 30)}
    return {"linhas_do_titulo": linhas, "textos": [texto | troca]}


class Dados(unittest.TestCase):
    def test_completo_passa(self):
        self.assertEqual(conferir.dos_dados(DADOS), [])

    def test_sem_a_medida_reprova(self):
        self.assertEqual(conferir.dos_dados(DADOS | {"medida": " "}), ["falta o subtítulo com a medida"])

    def test_cada_campo_do_rodape_e_cobrado(self):
        for campo in ("fonte", "data", "ressalva"):
            dados = copy.deepcopy(DADOS)
            dados["rodape"][campo] = ""
            self.assertEqual(conferir.dos_dados(dados), [f"falta no rodapé: {campo}"])
        self.assertEqual(len(conferir.dos_dados({k: v for k, v in DADOS.items() if k != "rodape"})), 3)

    def test_a_data_precisa_existir(self):
        for data, vale in (("Oct 21 to Dec 18 2026", True), ("last week", False), ("Feb 31 2026", False), ("Dec 24", False)):
            dados = DADOS | {"rodape": DADOS["rodape"] | {"data": data}}
            self.assertEqual(conferir.dos_dados(dados) == [], vale, data)


class Pagina(unittest.TestCase):
    def test_titulo_de_ate_duas_linhas(self):
        self.assertEqual(conferir.da_pagina(medida(linhas=2)), [])
        self.assertIn("título com 3 linhas", conferir.da_pagina(medida(linhas=3))[0])

    def test_letra_minima_do_desenho_e_do_rodape(self):
        self.assertEqual(conferir.da_pagina(medida(px=28)) + conferir.da_pagina(medida(px=26, rodape=True)), [])
        self.assertIn("letra de 27 px", conferir.da_pagina(medida(px=27))[0])
        self.assertIn("letra de 25 px", conferir.da_pagina(medida(px=25, rodape=True))[0])

    def test_texto_que_passa_da_area_reprova(self):
        self.assertIn("passa da área", conferir.da_pagina(medida(fora=True))[0])

    def test_texto_em_cima_de_texto_reprova(self):
        for caixa, reprova in (((50, 20, 200, 60), True), ((0, 30, 90, 60), False)):
            juntos = medida() | {"textos": medida()["textos"] + medida(caixa=caixa)["textos"]}
            self.assertEqual(any("em cima de texto" in a for a in conferir.da_pagina(juntos)), reprova, caixa)


class Imagem(unittest.TestCase):
    def test_branca_com_uma_cor_e_cinza_passa(self):
        self.assertEqual(conferir.da_imagem(png(cores=(VERDE, "#bcc0c8", "#101214"))), [])

    def test_outro_tamanho_reprova(self):
        for tamanho in ((1080, 1080), (1620, 2025)):
            self.assertIn("precisa ter 1080x1350", conferir.da_imagem(png(tamanho))[0])

    def test_fundo_creme_reprova(self):
        self.assertIn("o fundo não é branco puro", conferir.da_imagem(png(fundo=CREME)))

    def test_painel_escuro_com_moldura_branca_reprova(self):
        imagem = Image.open(io.BytesIO(png()))
        ImageDraw.Draw(imagem).rectangle((40, 40, 1040, 1310), fill="#0d1626")
        ImageDraw.Draw(imagem).rectangle((100, 100, 400, 200), fill=VERDE)
        saida = io.BytesIO()
        imagem.save(saida, "PNG")
        self.assertEqual(conferir.da_imagem(saida.getvalue()), ["o fundo não é branco puro"])

    def test_duas_cores_reprovam(self):
        self.assertEqual(conferir.da_imagem(png(cores=(VERDE, VERMELHO))), ["há mais de uma cor de destaque"])

    def test_sem_cor_reprova(self):
        self.assertEqual(conferir.da_imagem(png(cores=("#bcc0c8",))), ["falta a cor de destaque"])


@unittest.skipUnless(sync_playwright, "playwright não instalado: use o venv do vídeo")
class NoNavegador(unittest.TestCase):
    def desenhar(self, **troca):
        from scripts.imagem_post.__main__ import abrir, desenhar

        with sync_playwright() as motor:
            return desenhar(abrir(motor), DADOS | troca)[1]

    def test_a_imagem_das_cedulas_passa(self):
        self.assertEqual(self.desenhar(), [])

    def test_titulo_que_quebra_em_tres_linhas_reprova(self):
        self.assertTrue(any("título com 3 linhas" in a for a in self.desenhar(titulo=["One", "Two", "Three"])))

    def test_titulo_comprido_demais_reprova(self):
        self.assertTrue(any("passa da área" in a for a in self.desenhar(titulo=["A blind vote " * 6])))

    def test_numero_da_barra_curta_fica_fora_dela(self):
        barras = {"tipo": "barras", "total": 319, "linhas": [["High", 280, 1], ["Medium", 39], ["Low", 0]]}
        self.assertEqual(self.desenhar(**barras), [])
        with patch("scripts.imagem_post.molde.BARRA_CURTA", 0):
            self.assertTrue(any("passa da área" in a for a in self.desenhar(**barras)))
