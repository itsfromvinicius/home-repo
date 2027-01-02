import io
import itertools
import json
import os
import re
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from scripts.fabrica import painel_da_volta
from scripts.stress import decisoes, relatorio, volta
from scripts.test_crew_decisoes import DecisoesCase

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

RAIZ = Path(__file__).resolve().parents[2]
MOTOR = os.environ.get("STRESS_MOTOR", "chromium")


def abre():
    if not sync_playwright:
        return False
    try:
        with sync_playwright() as motor:
            getattr(motor, MOTOR).launch().close()
    except Exception:
        return False
    return True


def rodar(*argumentos):
    comando = [sys.executable, "-m", "scripts.stress", *argumentos, "--motor", MOTOR]
    return subprocess.run(comando, cwd=RAIZ, capture_output=True, text=True, timeout=240, check=False)


class Veredito(unittest.TestCase):
    def test_caso_pulado_e_falta_de_prova(self):
        self.assertEqual(relatorio.veredito(rodados=3, quebrados=0, pulados=1), "FALTA PROVA")
        self.assertEqual(relatorio.veredito(rodados=0, quebrados=0, pulados=0), "FALTA PROVA")

    def test_quebra_vale_mais_que_pulo(self):
        self.assertEqual(relatorio.veredito(rodados=3, quebrados=1, pulados=1), "FALHOU")

    def test_tudo_rodado_sem_quebra_passa(self):
        self.assertEqual(relatorio.veredito(rodados=3, quebrados=0, pulados=0), "PASSOU")


class Resumo(unittest.TestCase):
    def test_o_motivo_e_a_ultima_linha_de_erro_sem_recuo(self):
        rastro = "Traceback\n  raise Error\nValueError: primeiro\nAssertionError: ultimo\n  Error recuado\nfim\n"
        self.assertEqual(relatorio.motivo(rastro), "AssertionError: ultimo")
        self.assertEqual(relatorio.motivo("um\ndois\n\n"), "dois")
        self.assertEqual(len(relatorio.motivo("Error: " + "x" * 400)), 300)

    def test_diz_o_passo_que_quebrou_o_caso_pulado_e_o_tempo(self):
        class Caso(unittest.TestCase):
            agora = "tocar no botão"

            def __init__(self, nome):
                super().__init__(nome)
                self.nome = nome

            def id(self):
                return self.nome

            def passa(self):
                pass

            def quebra(self):
                self.fail("sumiu")

            def pula(self):
                self.skipTest("sem navegador")

        saida = io.StringIO()
        with redirect_stdout(saida), mock.patch.object(relatorio.time, "monotonic", side_effect=[100.0, 307.0]):
            relatorio.Suite(map(Caso, ("passa", "quebra", "pula"))).run(unittest.TestResult())
        self.assertEqual(
            saida.getvalue().splitlines()[1:],
            [
                "passou passa",
                "falhou quebra passo: tocar no botão: AssertionError: sumiu",
                "pulado pula falta de prova: sem navegador",
                "FALHOU",
                "Tempo: 207 s",
            ],
        )


class Comando(unittest.TestCase):
    def test_defeito_que_a_tela_nao_tem_como_ter_e_recusado(self):
        saida = rodar("volta", "--plantar", "clique-duplo")
        self.assertEqual(saida.returncode, 2, saida.stdout + saida.stderr)

    def test_motor_ausente_sai_como_falta_de_prova(self):
        ambiente = dict(os.environ, PLAYWRIGHT_BROWSERS_PATH=str(RAIZ / "nao-existe"))
        comando = [sys.executable, "-m", "scripts.stress", "volta", "--caso", "lista-vazia"]
        saida = subprocess.run(comando, cwd=RAIZ, env=ambiente, capture_output=True, text=True, timeout=120)
        self.assertEqual(saida.returncode, 1, saida.stdout + saida.stderr)
        self.assertIn("FALTA PROVA", saida.stdout)
        self.assertNotIn("PASSOU", saida.stdout)


def tela_falsa(classe, caso):
    tela = classe(caso, 390, dict(motor=MOTOR, plantar=None), None)
    tela.tela, tela.retratar = mock.MagicMock(), mock.Mock()
    tela.casa, tela.fotos = "http://copia", 0
    return tela


class SemNavegador(DecisoesCase):
    def test_a_rede_caida_da_volta_e_reconhecida_no_webkit(self):
        caso = tela_falsa(volta.Volta, "rede-caida")
        caso.entrar = mock.Mock()
        caso.tela.reload.side_effect = RuntimeError("Page.reload: Blocked by Web Inspector")
        caso.rede_caida()
        caso.tela.reload.side_effect = None
        with self.assertRaisesRegex(AssertionError, "recarregou sem avisar"):
            caso.rede_caida()

    def test_a_rede_caida_da_volta_deixa_print(self):
        caso = tela_falsa(volta.Volta, "rede-caida")
        caso.entrar = mock.Mock()
        caso.tela.reload.side_effect = RuntimeError("net::ERR_CONNECTION_REFUSED")
        caso.rede_caida()
        caso.retratar.assert_called_once_with("rede-caida@390-01")

    def test_a_volta_recebe_os_mesmos_campos_do_painel_real(self):
        caso = tela_falsa(volta.Volta, "lista-vazia")
        caso.crew = self.crew
        caso.entrar(["Uma entrega"])
        with open(os.path.join(self.crew.STATE, "volta.json"), encoding="utf-8") as f:
            dados = json.load(f)
        with mock.patch.object(painel_da_volta, "pedido_atual", return_value=None):
            reais = painel_da_volta.resumo(None)
        self.assertEqual(set(dados), {*reais, "lido_em"})

    def test_texto_cortado_reprova_mesmo_sem_a_pagina_alargar(self):
        caso = tela_falsa(volta.Volta, "texto-enorme")
        for cortados in ([], ["palavra-sem-fim"]):
            caso.tela.evaluate.side_effect = lambda codigo, *_, c=cortados: 390 if "scrollWidth" in codigo else c
            with self.subTest(cortados):
                if not cortados:
                    caso.conferir_tela()
                    continue
                with self.assertRaisesRegex(AssertionError, "texto cortado"):
                    caso.conferir_tela()

    def test_a_lista_cheia_da_volta_cabe_no_print_do_webkit(self):
        caso = tela_falsa(volta.Volta, "lista-cheia")
        caso.entrar = caso.contar = caso.conferir_tela = mock.Mock()
        caso.lista_cheia()
        itens = caso.entrar.call_args_list[0].args[0]
        altura_maxima_do_print, altura_de_um_par = 32767, 220
        self.assertLess(len(itens) * altura_de_um_par, altura_maxima_do_print)

    def test_pedido_cortado_ao_voltar_nao_e_erro_da_pagina(self):
        caso = tela_falsa(volta.Volta, "voltar-no-meio")
        caso.limitar, caso.erros = mock.Mock(), []
        falso = mock.MagicMock()
        with mock.patch.dict(sys.modules, {"playwright": falso, "playwright.sync_api": falso.sync_api}):
            caso.abrir_navegador()
        avisar = caso.tela.on.call_args.args[1]
        avisar("//copia/api/lista due to access control checks.")
        self.assertEqual(caso.erros, [])
        reais = ["TypeError: quebrou em http://copia/", "//fora.example/a due to access control checks."]
        for erro in reais:
            avisar(erro)
        self.assertEqual(caso.erros, reais)

    def test_so_vale_o_aviso_de_que_a_resposta_nao_saiu(self):
        codigo = f"globalThis.document = {{body: {{innerText: process.argv[1]}}}}; console.log(({decisoes.AVISO})())"
        avisos = {"Sem conexão. O que você tocar fica guardado aqui.": "false", "Sim NÃO enviada": "true"}
        for texto, vale in avisos.items():
            with self.subTest(texto):
                saida = subprocess.run(["node", "-e", codigo, texto], capture_output=True, text=True, check=True)
                self.assertEqual(saida.stdout.strip(), vale)

    def test_o_atalho_da_volta_aponta_um_link_so(self):
        dados = dict(pedido="Pedido", entregas=["Uma entrega"], abertas=[], tudo=True)
        topo = self.crew.module("crew_volta").topo(dados, 1)
        classe, _, destino = volta.ATALHO.lstrip(".").partition("[")
        links = [link for link in re.findall(r"<a [^>]*>", topo) if f'class="{classe}"' in link]
        self.assertEqual(len(links), 3)
        self.assertEqual(len([link for link in links if destino.rstrip("]") in link]), 1)


@unittest.skipUnless(abre(), "o navegador do Playwright não abre aqui")
class Navegador(unittest.TestCase):
    def passa(self, *argumentos):
        saida = rodar(*argumentos)
        self.assertEqual(saida.returncode, 0, saida.stdout + saida.stderr)
        self.assertIn("PASSOU", saida.stdout)
        self.assertRegex(saida.stdout, r"Tempo: \d+ s")
        return saida.stdout

    def quebra(self, passo, *argumentos):
        saida = rodar(*argumentos)
        self.assertEqual(saida.returncode, 1, saida.stdout + saida.stderr)
        self.assertIn("FALHOU", saida.stdout)
        self.assertIn(f"passo: {passo}", saida.stdout)
        pasta = Path(re.search(r"Provas: (\S+)", saida.stdout)[1])
        self.assertTrue(list(pasta.glob("FALHOU-*.png")))

    def test_decisoes_sem_defeito_passa_nos_sete_casos_e_nas_duas_larguras(self):
        saida = self.passa("decisoes")
        self.assertEqual(saida.count("\npassou "), 14, saida)

    def test_volta_sem_defeito_passa_nos_sete_casos_e_nas_duas_larguras(self):
        saida = self.passa("volta")
        self.assertEqual(saida.count("\npassou "), 14, saida)

    def test_clique_duplo_que_envia_duas_vezes(self):
        self.quebra("clique duplo na opção", "decisoes", "--caso", "clique-duplo", "--plantar", "clique-duplo")

    def test_texto_que_estoura_390(self):
        for tela, defeito in itertools.product(("decisoes", "volta"), ("largura", "corte")):
            with self.subTest(tela=tela, defeito=defeito):
                self.quebra("texto enorme na tela", tela, "--caso", "texto-enorme", "--plantar", defeito)

    def test_falha_de_rede_sem_aviso(self):
        self.quebra("aviso de rede caída", "decisoes", "--caso", "rede-caida", "--plantar", "rede")


if __name__ == "__main__":
    unittest.main()
