import contextlib
import io
import os
import unittest
from unittest import mock

from scripts.freios import principal
from scripts.freios.apoio_de_teste import RepositorioTemporario
from scripts.freios.contexto import RAIZ_PADRAO, carregar_json


class TesteDoPrincipal(unittest.TestCase):
    def setUp(self):
        self.repo = RepositorioTemporario()
        self.addCleanup(self.repo.limpar)
        self.repo.git("config", "user.email", carregar_json("limites.json")["autoria"]["emails_do_dono"][0])
        self.repo.escrever(".git/nomes.txt", "Fulana Inventada\n")
        lista = mock.patch.dict(os.environ, {"FREIOS_NOMES": str(self.repo.raiz / ".git" / "nomes.txt")})
        lista.start()
        self.addCleanup(lista.stop)

    def rodar(self, *argumentos):
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            codigo = principal.main([*argumentos, "--raiz", str(self.repo.raiz), "--sem-testes"])
        return codigo, saida.getvalue()

    def test_repositorio_limpo_sai_com_zero(self):
        self.repo.adicionar("a.md", "oi\n")
        codigo, saida = self.rodar("--commit")
        self.assertEqual(codigo, 0)
        self.assertIn("tudo certo", saida)

    def test_arquivo_grande_no_commit_sai_com_um_e_mostra_o_conserto(self):
        self.repo.adicionar("a.md", "x" * 20001)
        codigo, saida = self.rodar("--commit")
        self.assertEqual(codigo, 1)
        self.assertIn("a.md: 5.001 tokens, teto 5.000 (20001 bytes", saida)
        self.assertIn("Conserto:", saida)

    def test_no_commit_so_confere_o_que_esta_preparado(self):
        self.repo.adicionar("a.md", "oi\n")
        self.repo.commitar("um")
        self.repo.escrever("grande.md", "x" * 20001)
        self.assertEqual(self.rodar("--commit")[0], 0)

    def test_tudo_confere_o_indice_e_ignora_arquivo_nao_rastreado(self):
        self.repo.adicionar("a.md", "oi" + chr(10))
        self.repo.commitar("um")
        self.repo.escrever("grande.md", "x" * 20001)
        self.assertEqual(self.rodar("--tudo")[0], 0)
        self.repo.adicionar("grande.md", "x" * 20001)
        codigo, saida = self.rodar("--tudo")
        self.assertEqual(codigo, 1)
        self.assertIn("grande.md", saida)

    def test_commit_roda_tudo_o_que_e_por_arquivo_e_a_autoria(self):
        _, saida = self.rodar("--commit")
        self.assertEqual(
            [linha[2:] for linha in saida.splitlines() if linha.startswith(("✓", "✗"))],
            [v.ID for v in principal.POR_ARQUIVO] + ["autoria", "fronteiras"],
        )

    def test_tudo_roda_todas_as_verificacoes(self):
        self.repo.adicionar("a.md", "oi" + chr(10))
        _, saida = self.rodar("--tudo")
        rodadas = [
            linha[2:].split(":")[0].split(" ")[0] for linha in saida.splitlines() if linha.startswith(("✓", "✗"))
        ]
        esperadas = [v.ID for v in principal.POR_ARQUIVO + principal.DO_REPOSITORIO if v is not principal.testes]
        self.assertEqual(rodadas, esperadas)

    def test_so_roda_a_verificacao_pedida(self):
        self.repo.adicionar("a.md", "x" * 20001)
        _, saida = self.rodar("--commit", "--so", "binario")
        self.assertIn("✓ binario", saida)
        self.assertNotIn("tamanho", saida)

    def test_verificacao_desconhecida_sai_com_dois(self):
        self.repo.adicionar("a.md", "oi\n")
        self.assertEqual(self.rodar("--commit", "--so", "nao-existe")[0], 2)

    def test_lista_corta_os_achados_sem_completo(self):
        for numero in range(20):
            self.repo.adicionar(f"g{numero}.md", "x" * 20001)
        _, saida = self.rodar("--commit")
        self.assertIn("e mais 5", saida)
        _, completa = self.rodar("--commit", "--completo")
        self.assertNotIn("e mais", completa)

    def test_o_ci_roda_tudo_o_que_o_commit_roda_e_a_suite_inteira(self):
        tudo = principal.verificacoes_do_modo(principal.ler_argumentos(["--tudo"]))
        self.assertEqual([v.ID for v in principal.NO_COMMIT if v not in tudo], [])
        self.assertIn(principal.testes, tudo)
        self.assertNotIn(principal.testes, principal.NO_COMMIT)
        texto = (RAIZ_PADRAO / ".github/workflows/freios.yml").read_text(encoding="utf-8")
        self.assertIn("freios.py --tudo --sem-testes", texto)
        self.assertIn("parte: [1, 2, 3, 4, 5]\n", texto)
        self.assertIn("PARTE: ${{ matrix.parte }}/5\n        run: python -m unittest scripts.freios.partes\n", texto)

    def test_o_modo_push_nao_existe_mais(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            principal.ler_argumentos(["--push"])

    def test_sem_modo_e_erro(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            principal.ler_argumentos([])

    def test_descrever_acha_com_arquivo_e_linha(self):
        from scripts.freios.contexto import Achado

        self.assertEqual(principal.descrever(Achado("x", "a.py", "ruim", 3)), "a.py:3: ruim")
        self.assertEqual(principal.descrever(Achado("x", "", "ruim")), "ruim")


if __name__ == "__main__":
    unittest.main()
