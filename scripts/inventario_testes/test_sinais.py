import ast
import textwrap
import unittest

from scripts.inventario_testes import repetidos, sinais


def arvore(codigo):
    return ast.parse(textwrap.dedent(codigo))


def vistos(*linhas):
    corpo = "".join(f"    {linha}\n" for linha in linhas)
    return [sinal for _, sinal, _, _ in sinais.assercoes(ast.parse(f"def test_a(self):\n{corpo}"))]


class Assercoes(unittest.TestCase):
    def test_constante(self):
        for linha in ("self.assertTrue(True)", "self.assertEqual(-1, (1, 2))", "assert True", "assert 1 == 1"):
            self.assertEqual(vistos(linha), ["assert-constante"], linha)

    def test_valor_de_verdade_nao_e_constante(self):
        for linha in (
            "self.assertTrue(f())",
            "self.assertEqual(f(), 1)",
            "assert x",
            "self.assertTrue((f(),))",
            "self.fail('x')",
        ):
            self.assertEqual(vistos(linha), [], linha)

    def test_mesma_expressao_vale_para_igual_e_diferente(self):
        for linha in (
            "self.assertEqual(self.subir(), self.subir())",
            "self.assertNotEqual(uid(), uid())",
            "assert x == x",
        ):
            self.assertEqual(vistos(linha), ["mesma-expressao"], linha)

    def test_esperado_calculado_pela_mesma_funcao(self):
        self.assertEqual(vistos("self.assertEqual(selo(a), selo(b))"), ["mesma-funcao"])
        self.assertEqual(vistos("esperado = selo(a)", "self.assertEqual(selo(b), esperado)"), ["mesma-funcao"])

    def test_nao_ha_esperado_quando_se_espera_diferenca_ou_o_nome_muda_de_valor(self):
        self.assertEqual(vistos("self.assertNotEqual(selo(a), selo(b))"), [])
        self.assertEqual(vistos("x = 1", "x = selo(a)", "self.assertEqual(selo(b), x)"), [])
        self.assertEqual(vistos("self.assertEqual(len(a), len(b))"), [])
        self.assertEqual(vistos("self.assertEqual(ler(a), escrever(b))"), [])


class Pulos(unittest.TestCase):
    def test_decorador_apelido_funcao_e_corpo(self):
        fonte = arvore("""
            COM = unittest.skipUnless(TEM, "sem")
            def precisa(classe):
                return unittest.skipUnless(TEM, "sem")(classe)
            @precisa
            class A(unittest.TestCase):
                @COM
                def test_a(self):
                    self.skipTest("x")
                @unittest.expectedFailure
                def test_b(self):
                    raise unittest.SkipTest("y")
                @staticmethod
                def test_c(self):
                    raise ValueError("z")
        """)
        achados = sinais.pulos(fonte, sinais.apelidos_de_pulo(fonte))
        self.assertEqual([linha for linha, *_ in achados], [5, 7, 9, 10, 12])


class Repetidos(unittest.TestCase):
    def linhas(self, **arquivos):
        achados = repetidos.repetidos({nome: arvore(codigo) for nome, codigo in arquivos.items()})
        return [(arquivo, nome) for arquivo, _, _, nome, _ in achados]

    def test_corpo_igual_no_mesmo_contexto(self):
        codigo = """
            class A:
                def test_a(self):
                    self.assertEqual(f(), [])
                def test_b(self):
                    "docstring não muda o corpo"
                    self.assertEqual(f(), [])
        """
        self.assertEqual(self.linhas(a=codigo), [("a", "test_b")])

    def test_setup_base_decorador_ou_import_diferente_nao_e_duplicata(self):
        codigo = """
            from m import f
            class Base:
                def setUp(self):
                    self.x = 1
            class A(Base):
                def test_a(self):
                    f(self.x)
        """
        for trocado in (
            codigo.replace("self.x = 1", "self.x = 2"),
            codigo.replace("from m", "from n"),
            codigo.replace("def test_a", "@patch('m.g')\n                def test_a"),
            codigo.replace("class A(Base)", "class A(Outra)"),
        ):
            self.assertEqual(self.linhas(a=codigo, b=trocado), [])
        self.assertEqual(self.linhas(a=codigo, b=codigo), [("b", "test_a")])

    def test_base_importada_diferente_nao_e_duplicata(self):
        codigo = """
            from m import X, Y
            class A(X):
                def test_a(self):
                    f()
        """
        self.assertEqual(self.linhas(a=codigo, b=codigo.replace("A(X)", "A(Y)")), [])
