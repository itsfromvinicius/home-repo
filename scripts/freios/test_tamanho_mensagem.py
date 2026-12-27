import contextlib
import io
import unittest

from scripts.freios import principal, tamanho
from scripts.freios.apoio_de_teste import RepositorioTemporario, contexto_de_memoria
from scripts.freios.contexto import carregar_json

PASSOS = (
    ("listar os grupos", "Liste os grupos do arquivo"),
    ("qual mover primeiro", "Mova primeiro o grupo que menos depende do resto"),
    ("nome do arquivo novo", "Dê ao arquivo novo o nome do assunto"),
    ("dividir os testes junto", "Divida os testes junto"),
    ("conferir os imports", "Confira os imports"),
    ("markdown com índice e link", "deixe no original um índice com o link de cada um"),
    ("não espremer nem apagar", "Não esprema linhas nem apague código"),
)


class MensagemDoTeto(unittest.TestCase):
    def detalhe(self, tamanho_em_bytes):
        achados = tamanho.verificar(contexto_de_memoria({"nota.md": "a" * tamanho_em_bytes}))
        return [achado.detalhe for achado in achados]

    def test_diz_os_tokens_e_o_teto_em_tokens(self):
        self.assertEqual(self.detalhe(29200), ["7.300 tokens, teto 5.000 (29200 bytes, acima do teto de 20000)"])

    def test_um_byte_acima_ja_mostra_um_token_a_mais(self):
        self.assertTrue(self.detalhe(20001)[0].startswith("5.001 tokens, teto 5.000 "))

    def test_o_teto_continua_o_mesmo(self):
        self.assertEqual(carregar_json("limites.json")["tamanho"]["bytes_maximos"], 20000)
        self.assertEqual(self.detalhe(20000), [])

    def test_quem_e_barrado_le_os_tokens_e_cada_passo(self):
        repo = RepositorioTemporario()
        self.addCleanup(repo.limpar)
        repo.adicionar("nota.md", "a" * 29200)
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            codigo = principal.main(["--tudo", "--so", "tamanho", "--raiz", str(repo.raiz), "--base", "nenhuma"])
        self.assertEqual(codigo, 1)
        self.assertIn("nota.md: 7.300 tokens, teto 5.000", saida.getvalue())
        for nome, trecho in PASSOS:
            with self.subTest(passo=nome):
                self.assertIn(trecho, saida.getvalue())


if __name__ == "__main__":
    unittest.main()
