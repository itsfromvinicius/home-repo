import unittest
from types import SimpleNamespace
from unittest import mock

from scripts.fabrica import destravar, entrada, porteiro, rigor
from scripts.fabrica.test_passo import ACHADO, HEAD, VELHO
from scripts.fabrica.test_rigor import DA_FABRICA, oficial
from scripts.freios.github_api import corpos_em_ordem


class Trava(unittest.TestCase):
    def test_so_a_mescla_repete_a_pergunta_antiga(self):
        registros = corpos_em_ordem([oficial(head=VELHO, achado=ACHADO, pessoa="sim"), oficial(2)])
        dados = {"registros": registros, "head": HEAD, "arquivos": ["docs/x.md"]}
        for pedido, antes in (("mesclar", True), ("agent:implement", False)):
            with self.subTest(pedido):
                motivo, repete = rigor.trava(dados, pedido, True)
                self.assertIn("Exige pessoa: sim", motivo)
                self.assertIs(antes, repete)
        self.assertEqual((None, False), rigor.trava(dados, "mesclar", False))


class Leitura(unittest.TestCase):
    def test_conta_de_achados_que_nao_bate_vai_ao_chief(self):
        certo = oficial(achado=ACHADO)["body"]
        self.assertIsNone(rigor.motivo_nos_achados(certo))
        for conta in ("Achados: 0", "Achados: 2"):
            with self.subTest(conta):
                self.assertIn("não consegui ler", rigor.motivo_nos_achados(certo.replace("Achados: 1", conta)))
        self.assertIn("não consegui ler", rigor.motivo_nos_achados(certo.replace("Nota: 15", "Nota: 14")))
        self.assertIn("não consegui ler", rigor.motivo_nos_achados(oficial()["body"]))

    def test_duvida_de_produto_vai_ao_dono_antes_do_conserto(self):
        corpo = oficial(achado=ACHADO, pessoa="dúvida")["body"]
        for produto, motivo in (("sim", "há dúvida sobre uma decisão de produto"), ("não", None)):
            with self.subTest(produto):
                item = dict(oficial(), body=corpo.replace("Muda o produto: não", f"Muda o produto: {produto}"))
                self.assertEqual(motivo, rigor.achado_do_chief(corpos_em_ordem([item]), HEAD))

    def test_robo_nao_conserta_mudanca_sem_volta(self):
        arquivos = [{"filename": DA_FABRICA}]
        registros = corpos_em_ordem([oficial(achado=ACHADO)])
        for corpo, conserta in ((None, True), ("- **Door:** two-way", True), ("- **Door:** one-way", False)):
            with self.subTest(corpo):
                pr = {"body": corpo, "head": {"sha": HEAD}}
                self.assertIs(conserta, rigor.para_antes_do_conserto(arquivos, lambda: registros, pr) is None)


class Entrada(unittest.TestCase):
    def test_so_le_os_pareceres_quando_a_lista_de_arquivos_esta_inteira(self):
        pr = {"number": 12, "head": {"sha": HEAD}, "labels": []}
        for quantos, nome, leituras in ((1, DA_FABRICA, 3), (1, "docs/x.md", 1), (3000, DA_FABRICA, 1), (3001, "a", 1)):
            with self.subTest(quantos=quantos, nome=nome):
                arquivos = [{"filename": nome}] * quantos
                with (
                    mock.patch.object(entrada, "gh", return_value=pr),
                    mock.patch.object(porteiro, "parada", return_value=False),
                    mock.patch.object(porteiro, "do_repositorio", return_value=True),
                    mock.patch.object(entrada, "paginas", side_effect=[arquivos, [], []]) as paginas,
                ):
                    entrada.conferir_lista("o/r", "repos/o/r/pulls/12", pr, "agent:implement")
                self.assertEqual(leituras, paginas.call_count)


class Fim(unittest.TestCase):
    def test_a_janela_do_bloqueio_e_a_do_job_finish(self):
        hora = "2026-12-31T10:0{}:00+00:00".format
        jobs = [
            {"name": nome, "started_at": hora(a), "completed_at": hora(b)}
            for nome, a, b in (("agente", 5, 6), ("publish", 0, 1), ("finish", 2, 3))
        ]
        cliente = SimpleNamespace(pedir=lambda *_: {"jobs": jobs})
        for minuto, dentro in ((0, False), (2, True), (3, True), (4, False)):
            with self.subTest(minuto):
                quando = destravar.datetime.fromisoformat(hora(minuto))
                self.assertIs(dentro, destravar.bloqueou(cliente, 1, SimpleNamespace(quando=quando)))
