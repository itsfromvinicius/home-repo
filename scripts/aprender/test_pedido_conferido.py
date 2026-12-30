import contextlib
import io
import unittest
from unittest import mock

from scripts.aprender import papel, pedido_conferido
from scripts.aprender.test_papel import ComCaderno

LISTA = ["Opus 9.1", "Gemini 8 Neon", "DeepSeek V9.2"]


def problemas(texto, modelos=LISTA):
    return pedido_conferido.problemas_do_pedido(texto, modelos)


class Modelos(unittest.TestCase):
    def test_modelo_fora_da_lista_diz_a_linha_e_o_conserto(self):
        for nome in ("Opus 5", "Claude Sonnet 4.5", "gpt-5", "o3-pro", "gemini-2.5-pro", "grok-4", "Haiku 4.5"):
            with self.subTest(nome):
                (achado,) = problemas(f"IDEIA\nthe {nome} run")
                self.assertIn("linha 2: ", achado)
                self.assertIn("modelos-em-uso.json", achado)

    def test_modelo_da_lista_e_ferramenta_passam(self):
        self.assertEqual(
            problemas(
                "Claude Opus 9.1, gemini-8-neon, Gemini 8 and DeepSeek V9.2.\nClaude Code, Codex, a sonnet, Opus alone, 3 o 4"
            ),
            [],
        )

    def test_sem_a_lista_so_recusa_quem_cita_modelo_e_diz_como_criar(self):
        self.assertEqual(problemas("FATOS: the oven runs cold", None), [])
        (achado,) = problemas("Opus 9.1", None)
        self.assertIn('"modelos"', achado)


class Datas(unittest.TestCase):
    def test_fonte_de_fora_em_fatos_sem_data_e_recusada(self):
        for fonte in (
            "uma tabela pública",
            "a pesquisa X",
            "estudo",
            "índice",
            "benchmark",
            "ranking",
            "a contagem pública",
            "no npm",
            "o link",
            "https://x.dev",
            "tabela de 2025",
        ):
            with self.subTest(fonte):
                (achado,) = problemas(f"FATOS (conferidos):\n- {fonte}: 40\n")
                self.assertIn("linha 2: fonte de fora sem data", achado)

    def test_fonte_em_maiusculas_nao_encerra_os_fatos(self):
        for linha in ("RANKING: 40", "NPM: 40 downloads", "PESQUISA: 40"):
            with self.subTest(linha):
                self.assertEqual(len(problemas(f"FATOS:\n{linha}")), 1)
                (primeiro, segundo) = problemas(f"FATOS:\n{linha}\no estudo deu 40")
                self.assertIn("linha 2", primeiro)
                self.assertIn("linha 3", segundo)
        self.assertEqual(problemas("FATOS: 40\nFORMA: sem link"), [])

    def test_data_na_linha_ou_no_titulo_passa(self):
        for data in ("20/12/2025", "2025-12-20", "20 de dezembro de 2025", "dezembro de 2025"):
            with self.subTest(data):
                self.assertEqual(problemas(f"FATOS: ranking em {data}: 40"), [])
                self.assertEqual(problemas(f"FATOS (ranking, {data}):\n1. o ranking deu 40"), [])

    def test_data_que_nao_existe_nao_vale(self):
        for data in ("31/02/2026", "2026-13-01", "31 de abril de 2026", "00/12/2026"):
            with self.subTest(data):
                self.assertEqual(len(problemas(f"FATOS: pesquisa em {data}: 40")), 1)

    def test_fora_de_fatos_e_numero_dele_nao_contam(self):
        self.assertEqual(
            problemas("IDEIA: uma tabela\nFATOS: ele mediu 90 pães\nFORMA: sem link\nPROIBIDO AFIRMAR: ranking"), []
        )


class NoPapel(ComCaderno):
    def test_o_escritor_recusa_antes_do_neon_e_a_nota_dele_nao_conta(self):
        with (
            mock.patch.object(papel.neon, "perguntar", return_value="ok") as neon,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            with self.assertRaisesRegex(papel.ErroDoPapel, "linha 1"):
                papel.escrever(self.pasta, papel.Pedido("forno", "FATOS: a tabela diz 40"))
            neon.assert_not_called()
            self.assertEqual(
                papel.escrever(self.pasta, papel.Pedido("forno", "FATOS: 40", "compare a tabela do Opus 5")), "ok"
            )
