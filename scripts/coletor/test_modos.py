import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from itertools import combinations
from pathlib import Path
from unittest import mock

from scripts.coletor import __main__ as principal


class Modos(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(self.enterContext(tempfile.TemporaryDirectory())) / "persona"
        self.enterContext(redirect_stdout(io.StringIO()))

    def chamar(self, *opcoes):
        return principal.main(["--pasta", str(self.pasta), *opcoes])

    def test_modos_do_x_se_excluem_antes_de_abrir_a_pasta(self):
        modos = [("--liberar-x",), ("--x-uma-hora",), ("--remover-post", "123")]
        for um, outro in combinations(modos, 2):
            with (
                self.subTest(um=um, outro=outro),
                redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit) as erro,
            ):
                self.chamar(*um, *outro)
            self.assertEqual(erro.exception.code, 2)
            self.assertFalse(self.pasta.exists())

    def test_medir_e_remover_nao_iniciam_a_rotina_nem_um_ao_outro(self):
        with (
            mock.patch.object(principal, "rodar") as rotina,
            mock.patch.object(principal, "_leitor_x") as leitor,
            mock.patch.object(principal.x_leitura, "medir_uma_hora") as medir,
            mock.patch.object(principal, "remover_post") as remover,
        ):
            self.assertEqual(self.chamar("--remover-post", "https://x.com/teste/status/123"), 0)
            remover.assert_called_once_with(self.pasta, "x:123")
            leitor.assert_not_called()
            medir.assert_not_called()
            self.assertEqual(self.chamar("--x-uma-hora"), 0)
            leitor.assert_called_once_with(self.pasta)
            medir.assert_called_once_with(leitor.return_value)
            remover.assert_called_once()
            rotina.assert_not_called()

    def test_rotina_padrao_coleta_uma_vez_sem_transcrever_apagar_ou_exportar(self):
        with (
            mock.patch.object(principal, "coletar", return_value=[]) as coletar,
            mock.patch.object(principal, "montar", return_value=(True, [], [])) as montar,
            mock.patch.object(principal, "transcrever") as transcrever,
            mock.patch.object(principal.audio, "apagar") as apagar,
            mock.patch.object(principal.whatsapp_entrada, "apagar_guardadas") as apagar_pacote,
            mock.patch.object(principal.saida, "escrever") as escrever,
        ):
            self.assertEqual(self.chamar(), 0)
            coletar.assert_called_once_with(self.pasta, None)
            montar.assert_called_once_with(self.pasta)
            for acao in (transcrever, apagar, apagar_pacote, escrever):
                acao.assert_not_called()


if __name__ == "__main__":
    unittest.main()
