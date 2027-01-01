import unittest
from pathlib import PurePosixPath
from unittest.mock import patch

from scripts.freios import vizinhos
from scripts.freios.apoio_de_teste import RepositorioTemporario

TESTE = "import unittest\nfrom pacote import conta\n\n\nclass T(unittest.TestCase):\n    def test_a(self):\n        self.assertEqual(conta.X, 1)\n"


class TestesVizinhos(unittest.TestCase):
    def setUp(self):
        self.repo = RepositorioTemporario()
        self.addCleanup(self.repo.limpar)
        self.repo.adicionar("pacote/__init__.py", "")
        self.repo.adicionar("pacote/conta.py", "X = 1\n")
        self.repo.adicionar("pacote/test_soma.py", TESTE)
        self.repo.adicionar("pacote/test_alheio.py", "raise SystemExit(3)\n")
        self.repo.commitar("um")
        self.repo.git("update-ref", "refs/remotes/origin/main", "HEAD")

    def mudar(self, conteudo):
        self.repo.adicionar("pacote/conta.py", conteudo)
        self.repo.commitar("dois")

    def empurrar(self):
        codigo, linhas = vizinhos.conferir(self.repo.raiz, "origin/main")
        return codigo, "\n".join(linhas)

    def test_quebra_no_vizinho_segura_o_push_e_diz_o_comando(self):
        self.mudar("X = 2\n")
        codigo, saida = self.empurrar()
        self.assertEqual(codigo, 1)
        self.assertIn("python -m unittest pacote.test_soma", saida)

    def test_vizinho_verde_passa_sem_rodar_o_teste_alheio(self):
        self.mudar("X = 1\nY = 2\n")
        codigo, saida = self.empurrar()
        self.assertEqual(codigo, 0)
        self.assertIn("1 módulo(s)", saida)

    def test_teste_de_mesmo_nome_entra_mesmo_sem_importar_pelo_nome(self):
        self.repo.adicionar("pacote/test_conta.py", "X = 1\n")
        escolhidos = vizinhos.escolher(self.repo.raiz, [PurePosixPath("pacote/conta.py")])
        self.assertEqual(escolhidos, ["pacote.test_conta", "pacote.test_soma"])

    def test_passou_do_tempo_avisa_e_deixa_o_push_sair(self):
        self.mudar("import time\ntime.sleep(5)\nX = 2\n")
        with patch.object(vizinhos, "SEGUNDOS_NO_MAXIMO", 0.5):
            codigo, saida = self.empurrar()
        self.assertEqual(codigo, 0)
        self.assertIn("quem confere é o CI", saida)

    def test_pacote_que_falta_na_maquina_avisa_e_modulo_da_casa_que_falta_reprova(self):
        self.mudar("import pacote_que_nao_existe\nX = 2\n")
        codigo, saida = self.empurrar()
        self.assertEqual(codigo, 0)
        self.assertIn("falta o pacote pacote_que_nao_existe", saida)
        self.mudar("import pacote.apagado\nX = 2\n")
        self.assertEqual(self.empurrar()[0], 1)

    def test_o_que_nao_cabe_no_tempo_previsto_fica_para_o_ci(self):
        self.assertEqual(vizinhos.caber(["a", "b", "c"], {"a": 9.8, "b": 50}), ["c"])
        self.assertEqual(vizinhos.caber(["a", "c"], {"a": 9.7}), ["c", "a"])


if __name__ == "__main__":
    unittest.main()

    def test_so_confere_quando_o_push_leva_o_head(self):
        head = self.repo.git("rev-parse", "HEAD").strip()
        outro = "0" * 40
        linha = "refs/heads/a {} refs/heads/a {}\n".format
        self.assertTrue(vizinhos.envia_o_head(self.repo.raiz, linha(outro, outro) + linha(head, outro)))
        self.assertFalse(vizinhos.envia_o_head(self.repo.raiz, linha(outro, head)))
        self.assertFalse(vizinhos.envia_o_head(self.repo.raiz, ""))

    def test_conta_os_que_ficaram_de_fora_e_cala_quando_coube_tudo(self):
        self.repo.adicionar("pacote/test_conta.py", "X = 1\n")
        self.mudar("X = 1\nY = 2\n")
        self.assertNotIn("não cabem", self.empurrar()[1])
        with patch.object(vizinhos, "carregar_json", return_value={"modulos": {"pacote.test_soma": 99}}):
            codigo, saida = self.empurrar()
        self.assertEqual(codigo, 0)
        self.assertIn("aviso: 1 módulo(s)", saida)
