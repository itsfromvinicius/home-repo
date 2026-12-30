import contextlib
import json
import runpy
import unittest
from http.client import HTTPConnection
from unittest.mock import Mock, call, patch

from scripts.robo_facebook import __main__, apagar, postar, tela
from scripts.robo_facebook.falso import FacebookFalso
from scripts.robo_facebook.test_envio import Base


class Menu(Base):
    def setUp(self):
        super().setUp()
        self.pagina = Mock()
        self.robo = postar.Robo(self.casa, lambda _: contextlib.nullcontext(self.pagina), avisar=self.avisos.append)
        self.pagina.url = self.robo.base + "/100001"
        self.link = self.pagina.url + "/posts/123"
        self.artigo = Mock()
        self.menu = Mock()
        self.botao = Mock()
        self.artigo.get_by_role.side_effect = lambda papel, **_: self.menu if papel == "menu" else self.botao
        self.pagina.get_by_role.return_value.count.return_value = 0

    def consultar(self):
        with (
            patch.object(postar, "Robo", return_value=self.robo),
            patch.object(tela, "_no_perfil"),
            patch.object(tela, "_endereco", return_value=self.link),
            patch.object(tela, "sem_aviso"),
            patch.object(apagar, "_artigo", return_value=self.artigo),
        ):
            return __main__.main(["menu"])

    def test_lista_sem_escolher_e_fecha(self):
        itens = self.menu.get_by_role.return_value
        for quantidade, titulo in ((0, "NADA FEITO"), (1, "MENU"), (2, "NADA FEITO")):
            itens.count.return_value = quantidade
            itens.all_inner_texts.return_value = ["Edit post"] + ["Delete post"] * quantidade
            resultado = self.consultar()
            self.assertTrue(resultado.startswith(titulo + ":"), resultado)
            self.assertEqual(resultado.splitlines()[1:], itens.all_inner_texts.return_value)
            self.menu.wait_for.assert_called_with(state="hidden")
            self.pagina.keyboard.press.assert_called_with("Escape")
            self.pagina.goto.assert_called_with(self.link)
            itens.click.assert_not_called()
        self.assertEqual(self.botao.click.call_count, 3)

    def test_menu_estranho_ou_perfil_redirecionado(self):
        self.pagina.get_by_role.return_value.count.return_value = 1
        self.assertIn("NADA FEITO: menu já aberto", self.consultar())
        self.pagina.url = "https://example.org/100001"
        self.assertIn("NADA FEITO: perfil redirecionado", self.consultar())
        (self.casa / postar.PARAR).touch()
        self.assertIn("NADA FEITO: robô parado", self.consultar())
        self.botao.click.assert_not_called()


class Confirmacao(unittest.TestCase):
    def test_so_uma_janela_conhecida(self):
        pagina = Mock(url="https://www.facebook.com/100001/posts/123")
        pagina.evaluate.return_value = ""
        pagina.locator.return_value.count.return_value = 0
        pagina.locator.return_value.filter.return_value.count.return_value = 0
        janela = Mock()
        visiveis = Mock()
        comum = pagina.locator.return_value
        pagina.locator.side_effect = lambda seletor: visiveis if "alertdialog" in seletor else comum
        visiveis.count.return_value = 1
        janela.count.return_value = 1
        tela.sem_aviso(pagina=pagina, confirmacao=janela)
        with self.assertRaises(tela.Bloqueio):
            tela.sem_aviso(pagina)
        for quantas, esperadas in ((1, 0), (1, 2), (2, 1)):
            visiveis.count.return_value = quantas
            janela.count.return_value = esperadas
            with self.subTest(quantas=quantas, esperadas=esperadas), self.assertRaises(tela.Bloqueio):
                tela.sem_aviso(pagina, confirmacao=janela)

    def test_entrada_so_quando_executado(self):
        for nome in ("0", "__main__", "scripts.robo_facebook.__main__"):
            with self.subTest(nome), patch("sys.argv", ["robo"]), patch("builtins.print") as imprimir:
                runpy.run_path(__main__.__file__, run_name=nome)
                self.assertEqual(imprimir.call_args_list, [call(__main__.USO)] if nome == "__main__" else [])

    def test_saida_do_comando(self):
        with patch.object(__main__, "main") as main, patch("builtins.print"):
            for comando, resultado, codigo in (
                ("agora", "SAIU: link", None),
                ("menu", "NADA FEITO: opção desconhecida", 1),
                ("menu", "MENU: exclusão reconhecida", None),
                ("apagar", "NADA FEITO: parou", 1),
                ("ver", "texto", None),
                ("apagar", "APAGADO na mesma sessão", None),
                ("apagar", "RECUSADO: já houve tentativa", 1),
                ("apagar", "NÃO SEI: link disponível", 2),
            ):
                args = [comando, "a", "selo"]
                main.return_value = resultado
                with (
                    self.subTest(comando=comando, resultado=resultado),
                    patch("sys.argv", ["robo", *args]),
                    patch("sys.exit") as sair,
                ):
                    __main__.executar()
                    main.assert_called_with(args)
                    self.assertEqual(sair.call_args_list, [] if codigo is None else [call(codigo)])

    def test_servidor_preserva_os_dois_vizinhos(self):
        falso = FacebookFalso()
        self.addCleanup(falso.fechar)
        cliente = HTTPConnection(*falso.server_address, timeout=3)
        self.addCleanup(cliente.close)
        for caminho, falha in (
            ("/a", ""),
            ("/publicar", ""),
            ("/apagar", "continua"),
            ("/apagar", ""),
            ("/apagar", "z"),
        ):
            falso.falha = falha
            falso.no_ar = [{"id": i} for i in "abc"]
            falso.exclusoes.clear()
            cliente.request("POST", caminho, json.dumps({"id": "b"}))
            self.assertEqual(cliente.getresponse().status, 200)
            if caminho == "/apagar":
                self.assertEqual(falso.exclusoes, ["b"])
                self.assertEqual([p["id"] for p in falso.no_ar], list("abc" if falha == "continua" else "ac"))
            else:
                self.assertEqual(falso.exclusoes, [])
                self.assertEqual(len(falso.no_ar), 4)
