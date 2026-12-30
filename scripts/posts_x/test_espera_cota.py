import os
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from scripts import agy_contas
from scripts.posts_x import app, marcar, revisar
from scripts.posts_x.test_tela_pagina import CELULAR, Tela, sync_playwright


def cotas(*voltas):
    return mock.patch.object(agy_contas, "volta", side_effect=lambda casa: voltas[agy_contas.CONTAS.index(casa)])


def mudando(pasta):
    dados = revisar.ler(pasta)
    dados["posts"][0]["estado"] = "mudando"
    revisar.gravar(pasta, dados)


class Dados(unittest.TestCase):
    def setUp(self):
        temporaria = tempfile.TemporaryDirectory()
        self.addCleanup(temporaria.cleanup)
        self.enterContext(mock.patch.dict(os.environ, {"HOME": temporaria.name}))

    def test_so_espera_com_as_duas_contas_no_futuro(self):
        agora = time.time()
        for voltas, esperado in (
            ((agora + 900, agora + 60), agora + 60),
            ((agora + 900, 0), None),
            ((agora - 5, agora + 900), None),
        ):
            with self.subTest(voltas), cotas(*voltas):
                self.assertEqual(agy_contas.espera(), esperado)


@unittest.skipUnless(sync_playwright, "playwright não instalado: roda no CI")
class NaTela(Tela):
    APARELHO = CELULAR

    def abrir_mudando(self, volta):
        mudando(self.pasta)
        with cotas(volta, volta):
            self.abrir()
            return app.dados(self.pasta)["posts"][0]["espera_cota"]

    def estado(self):
        return self.pagina.evaluate(
            "async () => { const f = await import('./folhas.mjs'); const n = await import('./nucleo.mjs'); return f.estadoDe(n.post('a')); }"
        )

    def test_o_post_mudando_diz_ate_quando_espera_na_hora_de_fortaleza(self):
        volta = time.time() + 3600
        self.assertEqual(self.abrir_mudando(volta), volta)
        hora = datetime.fromtimestamp(volta, marcar.fila.fuso(self.pasta))
        self.assertEqual(self.estado(), f"Esperando cota até {hora:%H:%M}")

    def test_horario_que_ja_passou_nao_aparece(self):
        self.assertIsNone(self.abrir_mudando(time.time() - 60))
        self.pagina.evaluate("async () => { const n = await import('./nucleo.mjs'); n.post('a').espera_cota = 1; }")
        self.assertEqual(self.estado(), "O escritor está mudando")


class SemOutro(unittest.TestCase):
    def test_post_que_nao_esta_mudando_nao_leva_a_espera(self):
        with tempfile.TemporaryDirectory() as pasta:
            posts = Path(pasta, "persona/posts")
            posts.mkdir(parents=True)
            versao = {"n": 1, "texto": "x", "imagem": "", "mudou": ""}
            revisar.gravar(
                posts,
                {"posts": [{"id": "a", "titulo": "A", "estado": "aprovado", "versoes": [versao], "comentarios": []}]},
            )
            with cotas(time.time() + 60, time.time() + 60):
                self.assertIsNone(app.dados(posts)["posts"][0]["espera_cota"])
                mudando(posts)
                self.assertIsNotNone(app.dados(posts)["posts"][0]["espera_cota"])
