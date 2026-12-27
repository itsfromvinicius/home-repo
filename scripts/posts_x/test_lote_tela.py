import unittest
from unittest.mock import Mock, patch

from scripts.posts_x import lote_tela, test_tela_pagina


class Compartilhar(unittest.TestCase):
    def test_outro_tamanho_mantem_o_preparo_original(self):
        for tamanho in (3, 5):
            with self.subTest(tamanho), patch.object(test_tela_pagina, "sync_playwright") as iniciar:
                lote = lote_tela.Lote(unittest.FunctionTestCase(lambda: None) for _ in range(tamanho))
                resultado = lote.run(unittest.TestResult())
                self.assertEqual(resultado.testsRun, tamanho)
                self.assertTrue(resultado.wasSuccessful())
                iniciar.assert_not_called()

    def rodar(self, falha):
        visitas = []
        navegadores = [Mock(contexts=[]) for _ in range(4)]

        class Caso(unittest.TestCase):
            def test_abrir(self):
                visitas.append(self.navegador)
                if len(visitas) == 2:
                    falha(self.navegador)

        classes = [type(f"Tela{i}", (Caso,), {}) for i in range(4)]
        with patch.object(lote_tela, "CASOS", classes), patch.object(lote_tela.test_tela_pagina, "Tela", Caso):
            with (
                patch.object(test_tela_pagina, "sync_playwright") as iniciar,
                patch.object(lote_tela.logging, "warning") as aviso,
            ):
                abrir = iniciar.return_value.__enter__.return_value.webkit.launch
                abrir.side_effect = navegadores
                resultado = lote_tela.load_tests(unittest.defaultTestLoader, None, None).run(unittest.TestResult())
        self.assertEqual(resultado.testsRun, 4)
        self.assertEqual(len(visitas), 4)
        self.assertEqual(abrir.call_count, len(set(visitas)))
        for navegador in set(visitas):
            navegador.close.assert_called_once_with()
        return resultado, visitas, aviso

    def test_queda_ou_contexto_aberto_separa_os_proximos_sem_repetir(self):
        for falha in (lambda n: setattr(n.is_connected, "return_value", False), lambda n: n.contexts.append(object())):
            with self.subTest(falha):
                resultado, visitas, aviso = self.rodar(falha)
                self.assertTrue(resultado.wasSuccessful())
                aviso.assert_called_once()
                self.assertIs(visitas[0], visitas[1])
                self.assertEqual(len(set(visitas)), 3)

    def test_falha_e_erro_do_app_nao_viram_nova_tentativa(self):
        for erro in (AssertionError, TimeoutError):

            def falhar(navegador, erro=erro):
                raise erro("falhou no app")

            with self.subTest(erro):
                resultado, visitas, aviso = self.rodar(falhar)
                [(_, mensagem)] = resultado.failures + resultado.errors
                self.assertIn(erro.__name__ + ": falhou no app", mensagem)
                self.assertEqual(len(set(visitas)), 1)
                aviso.assert_not_called()
