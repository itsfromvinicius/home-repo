import json
import subprocess
import sys
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

from . import (
    app,
    conectar,
    dono,
    fila,
    ideias,
    outras,
    rascunho_ideia,
    revisar,
    toque,
)

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:
    sync_playwright = None

TELAS = Path(app.__file__).with_name("telas")
TEXTO = "Ideia de teste: <b>fica literal</b>\n e guarda a segunda linha."


def comando(pasta, *args, entrada=None):
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "scripts.posts_x",
            args[0],
            "--pasta",
            str(pasta),
            *args[1:],
        ],
        input=entrada,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


class Caixa(unittest.TestCase):
    def setUp(self):
        temporaria = TemporaryDirectory()
        self.addCleanup(temporaria.cleanup)
        self.pasta = Path(temporaria.name) / "posts"

    def ligar(self):
        ajuste = patch.object(fila, "PASTA", self.pasta)
        ajuste.start()
        self.addCleanup(ajuste.stop)
        servidor = app.servidor(self.pasta, 0, TELAS, None)
        self.addCleanup(servidor.server_close)
        threading.Thread(target=servidor.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.addCleanup(servidor.shutdown)
        return f"http://127.0.0.1:{servidor.server_port}/app/"

    def test_comando_anexa_na_mesma_ideia_e_recusa_nao_volta(self):
        ident, resposta = comando(self.pasta, "ideia", entrada=TEXTO).split(": ")
        self.assertEqual(resposta, "anotada em Meus posts → Outras ideias\n")
        pedido = {"acao": "abrir", "id": ident}
        self.assertEqual(ideias.consultar(self.pasta, pedido), {"texto": TEXTO, "rascunho": []})
        partes = ["Primeira", "Segunda", "Terceira\ninteira"]
        comando(self.pasta, "ideia-rascunho", ident, entrada=json.dumps(partes))
        self.assertEqual(ideias.consultar(self.pasta, pedido)["rascunho"], partes)
        self.assertEqual(
            ideias.decidir(self.pasta, pedido | {"acao": "aprovar"}),
            {"estado": "aprovada"},
        )
        self.assertEqual(ideias.consultar(self.pasta, {})["ideias"][0]["estado"], "aprovada")
        ideias.decidir(self.pasta, pedido | {"acao": "recusar"})
        repetida = comando(self.pasta, "ideia", entrada=TEXTO.upper())
        self.assertEqual(repetida, f"{ident}: já decidida antes; continua fora de Outras ideias\n")
        self.assertEqual(ideias.consultar(self.pasta, {})["ideias"], [])
        with self.assertRaises(ValueError):
            ideias.consultar(self.pasta, pedido)
        with self.assertRaises(ValueError):
            ideias.anexar(self.pasta, ident, partes)
        self.assertFalse((self.pasta / "fila.json").exists())
        self.assertFalse((self.pasta / "revisar").exists())

    def test_desfaz_apenas_a_mesma_decisao(self):
        primeira = ideias.anotar(self.pasta, TEXTO)
        aprovada = ideias.anotar(self.pasta, "Aprovada antes")
        recusada = ideias.anotar(self.pasta, "Recusada antes")
        ideias.decidir(self.pasta, {"id": aprovada, "acao": "aprovar"})
        ideias.decidir(self.pasta, {"id": recusada, "acao": "recusar"})
        antes = ideias._ler(self.pasta)
        for acao, estado in (("aprovar", "aprovada"), ("recusar", "recusada")):
            with self.subTest(acao=acao):
                pedido = {"id": primeira, "tentativa": str(uuid4())}
                ideias.decidir(self.pasta, pedido | {"acao": acao})
                self.assertEqual(ideias._ler(self.pasta)[primeira]["estado"], estado)
                with self.assertRaises(ValueError):
                    ideias.decidir(self.pasta, pedido | {"acao": "recusar"})
                with self.assertRaises(ValueError):
                    ideias.decidir(self.pasta, pedido | {"acao": "desfazer", "tentativa": str(uuid4())})
                ideias.decidir(self.pasta, pedido | {"acao": "desfazer"})
                volta = ideias._ler(self.pasta)[primeira]
                self.assertEqual((volta["texto"], volta["estado"]), (TEXTO, "pendente"))
                with self.assertRaises(ValueError):
                    ideias.decidir(self.pasta, pedido | {"acao": "desfazer"})
        depois = ideias._ler(self.pasta)
        self.assertEqual((depois[aprovada], depois[recusada]), (antes[aprovada], antes[recusada]))

    def test_decisao_sem_ideia_ou_com_tentativa_invalida_nao_muda_a_caixa(self):
        ident = ideias.anotar(self.pasta, TEXTO)
        arquivo = self.pasta / ideias.ARQUIVO
        ideias.decidir(self.pasta, {"id": ident, "acao": "aprovar"})
        antes = arquivo.read_bytes()
        for errado in ({"id": "ausente"}, {"id": None}, {"id": [ident]}, {"tentativa": "x"}, {"acao": "desfazer"}):
            with self.subTest(errado=errado), self.assertRaises(ValueError):
                ideias.decidir(self.pasta, {"id": ident, "acao": "recusar"} | errado)
            self.assertEqual(arquivo.read_bytes(), antes)

    def test_preparo_sobrevive_a_queda_desfazer_e_reescrita(self):
        def pedir(acao, **campos):
            return outras._despachar(self.pasta, {"acao": acao, "id": ident, **campos})

        ident = ideias.anotar(self.pasta, TEXTO)
        tentativa = str(uuid4())
        pedir("aprovar", tentativa=tentativa)
        self.assertEqual(pedir("hoje")["preparar"], [ident])

        def escrever(persona, origem, fatos):
            self.assertEqual(persona, self.pasta.parent)
            self.assertEqual(origem, ident)
            self.assertIn(TEXTO, fatos)
            pedir("desfazer", tentativa=tentativa)
            falha.start()
            return "You can fold this paper moon."

        with patch.object(rascunho_ideia, "_pedir", side_effect=escrever) as escritor:
            falha = patch.object(ideias, "_gravar", side_effect=OSError)
            self.addCleanup(falha.stop)
            with self.assertRaises(OSError):
                pedir("preparar")
            falha.stop()
            dados = revisar.ler(self.pasta)
            (post,) = dados["posts"]
            self.assertEqual(post["estado"], "para revisar")
            self.assertEqual(post["versoes"][0]["texto"], "You can fold this paper moon.")
            self.assertTrue(revisar.aviso_texto(post["versoes"][0]))
            revisar.nova_versao(post, "The sky has two stars.", "", "reescrita")
            revisar.gravar(self.pasta, dados)
            self.assertEqual(pedir("hoje")["preparar"], [ident])
            pedir("preparar")
            pedir("aprovar", tentativa=str(uuid4()))
            pedir("preparar")
            escritor.assert_called_once()
        self.assertEqual(post["ideia_id"], ident)
        self.assertEqual(revisar.ler(self.pasta), dados)
        self.assertEqual(pedir("hoje")["preparar"], [])
        self.assertFalse((self.pasta / "fila.json").exists())

    def test_vazio_e_recusa_nao_pedem_post(self):
        hoje = {"acao": "hoje"}
        self.assertEqual(outras._despachar(self.pasta, hoje)["preparar"], [])
        ident = ideias.anotar(self.pasta, TEXTO)
        ideias.decidir(self.pasta, {"acao": "recusar", "id": ident})
        self.assertEqual(outras._despachar(self.pasta, hoje)["preparar"], [])
        self.assertEqual(revisar.ler(self.pasta)["posts"], [])

    def guardar(self, caixa):
        ideias._gravar(self.pasta, caixa)

    def test_ideia_do_dono_fica_no_topo_e_a_lista_vem_em_paginas(self):
        for n in range(21):
            ideias.anotar(self.pasta, f"Ideia {n}")
        caixa = ideias._ler(self.pasta)
        alheia = ideias.identidade("de fora")
        self.guardar(caixa | {alheia: {"texto": "de fora", "dono": False, "data": "9999", "pontos": 9}})
        primeira = ideias.consultar(self.pasta, {})
        self.assertEqual([i["titulo"] for i in primeira["ideias"]], [f"Ideia {n}" for n in range(20, 0, -1)])
        self.assertEqual((primeira["total"], primeira["anterior"]), (22, None))
        segunda = ideias.consultar(self.pasta, {"inicio": 20})
        self.assertEqual([i["titulo"] for i in segunda["ideias"]], ["Ideia 0", "de fora"])
        self.assertEqual(segunda["anterior"], 0)
        for inicio in (-1, "0", True):
            with self.assertRaises(ValueError):
                ideias.consultar(self.pasta, {"inicio": inicio})

    def test_repetir_guarda_a_primeira_e_o_dono_assume_a_ideia_alheia(self):
        frase = "Xícara turquesa inventada"
        ident = ideias.anotar(self.pasta, frase)
        antes = ideias._ler(self.pasta)
        self.assertEqual(ideias.anotar(self.pasta, f" {'  '.join(frase.upper().split())}\n"), ident)
        self.assertEqual(ideias._ler(self.pasta), antes)
        self.guardar({ident: {"texto": frase.lower(), "dono": False, "data": "2026", "rascunho": ["Parte"]}})
        ideias.anotar(self.pasta, frase)
        self.assertEqual(
            ideias.consultar(self.pasta, {"acao": "abrir", "id": ident}),
            {"texto": frase, "rascunho": ["Parte"]},
        )
        self.assertTrue(ideias.consultar(self.pasta, {})["ideias"][0]["dono"])

    def test_vazio_rascunho_torto_e_acao_estranha_nao_gravam(self):
        with self.assertRaises(ValueError):
            ideias.anotar(self.pasta, " \n")
        ident = ideias.anotar(self.pasta, "x" * 136)
        self.assertEqual(ideias.consultar(self.pasta, {})["ideias"][0]["titulo"], "x" * 135 + "…")
        antes = ideias._ler(self.pasta)
        for partes in ("texto", [], ["boa", " "], [1]):
            with self.assertRaises(ValueError):
                ideias.anexar(self.pasta, ident, partes)
        with self.assertRaises(ValueError):
            ideias.decidir(self.pasta, {"acao": "apagar", "id": ident})
        self.assertEqual(ideias._ler(self.pasta), antes)

    def test_dono_le_e_decide_pelo_app_e_pedido_torto_e_recusado(self):
        url = self.ligar() + "ideias"
        ident = ideias.anotar(self.pasta, TEXTO)

        def pedir(corpo):
            with urlopen(Request(url, corpo, {"X-Na-Mao": "1"}), timeout=3) as resposta:
                return json.loads(resposta.read())

        with patch.object(dono, "e_o_dono", return_value=True):
            self.assertEqual(pedir(json.dumps({"acao": "abrir", "id": ident}).encode())["texto"], TEXTO)
            for corpo in (b"[]", b"{", b'{"acao": "apagar"}', b'{"acao": "listar"}' + b" " * 1024):
                with self.subTest(corpo=corpo[:20]), self.assertRaises(HTTPError) as erro:
                    pedir(corpo)
                self.assertEqual(erro.exception.code, 409)
            aprovar = json.dumps({"acao": "aprovar", "id": ident}).encode()
            self.assertEqual(pedir(aprovar), {"estado": "aprovada"})
            self.assertEqual(pedir(b'{"acao": "listar"}')["ideias"][0]["estado"], "aprovada")

    def test_lista_no_dom_sem_navegador(self):
        subprocess.run(["node", "--test", TELAS / "outras.test.cjs"], check=True)

    def test_sem_dono_nao_le_nem_decide(self):
        url = self.ligar() + "ideias"
        for acao in ("listar", "abrir", "recusar", "desfazer", "preparar"):
            with (
                patch.object(dono, "e_o_dono", return_value=False),
                patch.object(ideias, "_ler") as ler,
            ):
                pedido = Request(url, json.dumps({"acao": acao}).encode(), {"X-Na-Mao": "1"})
                with self.assertRaises(HTTPError) as erro:
                    urlopen(pedido, timeout=3)
                self.assertEqual(erro.exception.code, 403)
                self.assertEqual(erro.exception.headers["Cache-Control"], "no-store")
                ler.assert_not_called()


@unittest.skipUnless(sync_playwright, "Playwright é instalado no CI")
class Navegador(unittest.TestCase):
    def _abrir(self, browser, url):
        pagina = browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True, service_workers="block")
        pagina.goto(url)
        pagina.locator("#outras").tap()
        expect(pagina.get_by_text("Ideia 1 de 5")).to_be_visible()
        return pagina

    def _decidir(self, pagina, verbo):
        pagina.wait_for_timeout(360)
        with pagina.expect_response(lambda r: r.url.endswith("/app/ideias")) as resposta:
            pagina.locator("#ideias").get_by_role("button", name=verbo, exact=True).tap()
        self.assertEqual(resposta.value.status, 200)
        expect(pagina.get_by_text("salvo.", exact=False)).to_be_visible()

    def _falhar(self, pagina, caixa):
        texto = pagina.locator(".ideia-texto").inner_text()
        antes = (caixa.pasta / ideias.ARQUIVO).read_bytes()
        with patch.object(ideias, "_gravar", side_effect=PermissionError):
            pagina.wait_for_timeout(360)
            with pagina.expect_response(lambda r: r.url.endswith("/app/ideias")) as resposta:
                pagina.get_by_role("button", name="Recusar", exact=True).tap()
            self.assertEqual(resposta.value.status, 409)
        expect(pagina.get_by_role("alert")).to_have_text("Não deu para salvar. A ideia voltou.")
        expect(pagina.locator(".ideia-texto")).to_have_text(texto)
        self.assertEqual((caixa.pasta / ideias.ARQUIVO).read_bytes(), antes)

    def test_hoje_em_tela_de_390(self):
        caixa = Caixa()
        caixa.setUp()
        self.addCleanup(caixa.doCleanups)
        url = caixa.ligar()
        for n in range(10):
            ideias.anotar(caixa.pasta, f"Bilhete lunar {n:03}")
        dados = ideias._ler(caixa.pasta)
        for n, item in enumerate(dados.values()):
            item["assunto"] = f"Assunto {n % 5}"
            if n == 0:
                item.update(
                    pontos=20,
                    texto="\n\n".join(f"Parágrafo de ensaio {i:02} sobre o telescópio de papel." for i in range(24)),
                    origens=[{"fonte": "Atlas turquesa do observatório feito de papel reciclado"}],
                    rascunho=["Primeira parte do mirante em miniatura", "Última linha do rascunho do mirante"],
                )
        ideias._gravar(caixa.pasta, dados)
        with (
            patch.object(dono, "e_o_dono", return_value=True),
            patch.object(toque, "relogio_ligado", return_value=False),
            patch.object(conectar, "conectado", return_value=False),
            patch.object(rascunho_ideia, "_pedir", side_effect=lambda _, i, f: "Paper sky " + i[-8:]),
            sync_playwright() as pw,
        ):
            browser = pw.webkit.launch()
            pagina = self._abrir(browser, url)
            self._exercitar(pagina, caixa)
            browser.close()

    def _rolar_ate_origem(self, pagina):
        corpo = pagina.locator(".ideia-conteudo")
        corpo.hover(position={"x": 15, "y": 30})
        pagina.mouse.wheel(0, 10000)
        pagina.wait_for_function(
            """() => {
              const corpo = document.querySelector('.ideia-conteudo');
              return corpo.scrollTop > 0 && corpo.scrollHeight - corpo.scrollTop - corpo.clientHeight < 2;
            }""",
            timeout=5000,
        )
        origem = pagina.locator(".ideia-contexto")
        expect(origem).to_contain_text("observatório feito de papel reciclado")
        self.assertTrue(
            origem.evaluate("""no => {
          const corpo = no.parentElement.getBoundingClientRect();
          const limite = document.querySelector('#ideias footer').getBoundingClientRect().top;
          const texto = document.createRange();
          texto.selectNodeContents(no);
          const linhas = [...texto.getClientRects()];
          return linhas.length >= 2 && linhas.every(r => r.top >= corpo.top && r.bottom <= limite);
        }""")
        )
        return corpo.evaluate("no => no.scrollTop")

    def _reler_aprovada(self, pagina):
        pagina.get_by_role("button", name="Aprovadas", exact=True).tap()
        expect(pagina.get_by_text("Aprovar não publica.", exact=False)).to_be_visible()
        expect(pagina.get_by_role("button", name="Aprovar", exact=True)).to_be_hidden()
        pagina.get_by_role("button", name="Ler ideia", exact=True).tap()
        expect(pagina.get_by_text("Última linha do rascunho do mirante")).to_be_visible()
        pagina.get_by_role("button", name="Hoje", exact=True).tap()
        expect(pagina.get_by_text("Ideia 2 de 5")).to_be_visible()

    def _exercitar(self, pagina, caixa):
        primeiro = pagina.locator(".ideia-texto").inner_text()
        expect(pagina.get_by_role("button", name="Fio · só para avaliar")).to_be_hidden()
        posicao = self._rolar_ate_origem(pagina)
        self._falhar(pagina, caixa)
        self.assertGreaterEqual(pagina.locator(".ideia-conteudo").evaluate("no => no.scrollTop"), posicao - 1)
        aviso = pagina.get_by_role("alert")
        botoes = [pagina.get_by_role("button", name=n, exact=True) for n in ("Aprovar", "Recusar")]
        fixos = [item.bounding_box() for item in (aviso, *botoes)]
        pagina.locator(".ideia-conteudo").hover(position={"x": 15, "y": 30})
        pagina.mouse.wheel(0, -10000)
        pagina.wait_for_function("document.querySelector('.ideia-conteudo').scrollTop === 0", timeout=5000)
        self.assertGreater(pagina.locator(".ideia-contexto").bounding_box()["y"], fixos[0]["y"])
        self._rolar_ate_origem(pagina)
        self.assertEqual([item.bounding_box() for item in (aviso, *botoes)], fixos)
        ultima = pagina.get_by_text("Última linha do rascunho do mirante")
        expect(ultima).to_be_hidden()
        rascunho = pagina.get_by_role("button", name="Ver rascunho inteiro")
        rascunho.tap()
        expect(ultima).to_be_visible()
        rascunho.tap()
        expect(ultima).to_be_hidden()
        with patch.object(rascunho_ideia, "_pedir", return_value=""):
            self._decidir(pagina, "Aprovar")
            repetir = pagina.get_by_role("button", name="Tentar de novo")
            expect(repetir).to_be_visible()
        repetir.tap()
        expect(pagina.get_by_text("Rascunho pronto", exact=False)).to_be_visible()
        self._reler_aprovada(pagina)
        pagina.get_by_text("Desfazer", exact=True).tap()
        expect(pagina.locator(".ideia-texto")).to_have_text(primeiro)
        self._decidir(pagina, "Recusar")
        pagina.get_by_text("Já viraram post").tap()
        expect(pagina.get_by_text("Nenhum post vinculado.")).to_be_visible()
        pagina.get_by_role("button", name="Fio · só para avaliar").tap()
        expect(pagina.get_by_text("Não há fio disponível", exact=False)).to_be_visible()
        pagina.get_by_role("button", name="Voltar à lista").tap()
        pagina.get_by_text("Hoje", exact=True).tap()
        expect(pagina.get_by_text("Ideia 2 de 5")).to_be_visible()
        for _ in range(4):
            self._decidir(pagina, "Aprovar")
        expect(pagina.get_by_text("Por hoje é isso")).to_be_visible()
        expect(pagina.get_by_text("Rascunho pronto", exact=False)).to_be_visible()
        pagina.locator("#ideias header button").tap()
        expect(pagina.get_by_text("Texto ainda sem revisão", exact=False).first).to_be_visible()
        self.assertFalse((caixa.pasta / "fila.json").exists())
        self.assertEqual(len(revisar.ler(caixa.pasta)["posts"]), 5)
        pagina.locator("#outras").tap()
        expect(pagina.get_by_text("Por hoje é isso")).to_be_visible()
        expect(pagina.get_by_role("button", name="Desfazer")).to_be_visible()
        pagina.get_by_role("button", name="Ver mais 5", exact=True).tap()
        expect(pagina.get_by_text("Ideia 1 de 5")).to_be_visible()
        expect(pagina.locator(".ideia-texto")).to_have_count(1)
        estados = [i.get("estado", "pendente") for i in ideias._ler(caixa.pasta).values()]
        self.assertEqual(estados.count("pendente"), 5)
