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
        for linha in (
            "self.assertTrue(True)",
            "self.assertEqual(-1, (1, 2))",
            "assert True",
            "assert 1 == 1",
            "self.assertTrue(1 == 1)",
            "self.assertFalse(1 > 2)",
            "self.assertEqual({'a': 1}, {'a': 2})",
        ):
            self.assertEqual(vistos(linha), ["assert-constante"], linha)

    def test_valor_de_verdade_nao_e_constante(self):
        for linha in (
            "self.assertTrue(f())",
            "self.assertEqual(f(), 1)",
            "assert x",
            "self.assertTrue((f(),))",
            "self.assertTrue(f() > 1)",
            "self.assertTrue(1 > f())",
            "self.assertEqual({'a': f()}, {'a': 1})",
            "self.assertEqual({**x}, {})",
            "self.assertEqual({f(): 1}, {1: 1})",
            "self.assertTrue()",
            "self.assertTrue(x == x < y)",
            "self.assertTrue(x > x)",
            "self.assertTrue(x != x)",
            "assert x is not x",
            "self.fail('x')",
        ):
            self.assertEqual(vistos(linha), [], linha)

    def test_mesma_expressao_vale_para_igual_e_diferente(self):
        for linha in (
            "self.assertEqual(self.subir(), self.subir())",
            "self.assertNotEqual(uid(), uid())",
            "assert x == x",
            "assert x is x",
            "self.assertTrue(x == x)",
        ):
            self.assertEqual(vistos(linha), ["mesma-expressao"], linha)

    def test_assert_false_compara_os_lados_de_uma_diferenca(self):
        for linha, esperado in (
            ("self.assertFalse(x != x)", ["mesma-expressao"]),
            ("self.assertFalse(x is not x)", ["mesma-expressao"]),
            ("self.assertFalse(selo(a) != selo(b))", ["mesma-funcao"]),
            ("self.assertFalse(1 != 2)", ["assert-constante"]),
            ("self.assertFalse(a != b)", []),
            ("self.assertFalse(selo(a) == selo(b))", []),
            ("self.assertFalse(x == x)", []),
            ("self.assertFalse(x != x != y)", []),
            ("self.assertFalse()", []),
        ):
            self.assertEqual(vistos(linha), esperado, linha)

    def test_auxiliar_do_projeto_nao_se_confunde_com_o_da_biblioteca(self):
        for nome in ("codec.dumps", "codec.loads", "codec.len", "projeto.normpath", "dumps", "join"):
            self.assertEqual(vistos(f"self.assertEqual({nome}(a), {nome}(b))"), ["mesma-funcao"], nome)
        for nome in ("json.dumps", "json.loads", "os.path.normpath", "len"):
            self.assertEqual(vistos(f"self.assertEqual({nome}(a), {nome}(b))"), [], nome)

    def test_metodo_comum_de_um_objeto_nao_e_funcao_do_projeto(self):
        for nome in ("self.perfil.read_text", "(raiz / 'a').read_bytes", "' '.join", "dados.get"):
            self.assertEqual(vistos(f"antes = {nome}(a)", f"self.assertEqual({nome}(b), antes)"), [], nome)

    def test_import_diz_de_quem_e_o_auxiliar(self):
        for importa, nome, esperado in (
            ("from json import dumps", "dumps", []),
            ("from json import dumps as d", "d", []),
            ("import json as j", "j.loads", []),
            ("import os", "os.path.join", []),
            ("import os.path", "os.path.join", []),
            ("from os.path import dirname", "dirname", []),
            ("from os.path import realpath", "realpath", []),
            ("from os import path", "path.join", []),
            ("from pathlib import Path", "Path", []),
            ("import pathlib", "pathlib.Path", []),
            ("from codec import Path", "Path", ["mesma-funcao"]),
            ("from codec import sorted", "sorted", ["mesma-funcao"]),
            ("import codec as json", "json.dumps", ["mesma-funcao"]),
            ("import codec", "codec.get", ["mesma-funcao"]),
            ("import codec.texto", "codec.texto.join", ["mesma-funcao"]),
            ("import codec.texto", "codec.join", ["mesma-funcao"]),
            ("from . import json", "json.dumps", ["mesma-funcao"]),
            ("from .json import dumps", "dumps", ["mesma-funcao"]),
            ("import os", "os.environ.get", []),
            ("import pathlib", "pathlib.Path('a').read_text", []),
            ("from pathlib import Path", "Path.home().joinpath('a').read_text", []),
            ("import modulo", "modulo.ARQUIVO.read_bytes", []),
            ("from projeto import codec", "codec.join", ["mesma-funcao"]),
            ("import projeto.codec as c", "c.join", ["mesma-funcao"]),
            ("import codec as c", "codec.get", []),
        ):
            linhas = (importa, f"self.assertEqual({nome}(a), {nome}(b))")
            self.assertEqual(vistos(*linhas), esperado, importa)

    def test_esperado_calculado_pela_mesma_funcao(self):
        self.assertEqual(vistos("self.assertEqual(selo(a), selo(b))"), ["mesma-funcao"])
        self.assertEqual(vistos("self.assertTrue(selo(a) == selo(b))"), ["mesma-funcao"])
        self.assertEqual(vistos("esperado = selo(a)", "self.assertEqual(selo(b), esperado)"), ["mesma-funcao"])

    def test_nao_ha_esperado_quando_se_espera_diferenca_ou_o_nome_muda_de_valor(self):
        self.assertEqual(vistos("self.assertNotEqual(selo(a), selo(b))"), [])
        self.assertEqual(vistos("x = 1", "x = selo(a)", "self.assertEqual(selo(b), x)"), [])
        self.assertEqual(vistos("self.assertEqual(len(a), len(b))"), [])
        self.assertEqual(vistos("self.assertEqual(json.loads(a), json.loads(b))"), [])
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

    def test_auxiliar_import_condicional_ou_argumento_da_classe_diferente_nao_e_duplicata(self):
        codigo = """
            if NOVO:
                from m import f
            class Falso:
                v = 1
            class A(Base, modo=1):
                def test_a(self):
                    f(Falso.v)
        """
        for trocado in (
            codigo.replace("from m", "from n"),
            codigo.replace("v = 1", "v = 2"),
            codigo.replace("modo=1", "modo=2"),
        ):
            self.assertEqual(self.linhas(a=codigo, b=trocado), [])
        com_main = (
            codigo
            + """
            if __name__ == "__main__":
                unittest.main()
        """
        )
        self.assertEqual(self.linhas(a=codigo, b=com_main), [("b", "test_a")])
        com_outra_classe = (
            codigo
            + """
            class B:
                def test_b(self):
                    g()
        """
        )
        self.assertEqual(self.linhas(a=codigo, b=com_outra_classe), [("b", "test_a")])

    def test_caminho_do_proprio_arquivo_ou_import_relativo_prende_a_duplicata_ao_lugar(self):
        def codigo(linha):
            return arvore(f"""
                {linha}
                class A:
                    def test_a(self):
                        f()
            """)

        def achados(linha, *arquivos):
            return len(repetidos.repetidos({arquivo: codigo(linha) for arquivo in arquivos}))

        self.assertEqual(achados("AQUI = __file__", "p/a.py", "p/b.py"), 0)
        self.assertEqual(achados("from . import f", "p/a.py", "q/a.py"), 0)
        self.assertEqual(achados("from . import f", "p/a.py", "p/b.py"), 1)
        self.assertEqual(achados("from m import f", "p/a.py", "q/a.py"), 1)
