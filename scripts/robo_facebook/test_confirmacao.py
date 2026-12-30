import json
import runpy
import unittest
from http.client import HTTPConnection
from unittest.mock import Mock, call, patch

from scripts.robo_facebook import __main__, tela
from scripts.robo_facebook.falso import FacebookFalso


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
