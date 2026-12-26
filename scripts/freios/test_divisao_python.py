import unittest

from scripts.freios import divisao_python

FONTE = b"""import os

LIMITE = 3


class Desconto:
    def aplicar(self):
        return validar(LIMITE)


def validar(x):
    return x


def par(n):
    return impar(n)


def impar(n):
    return par(n)


def main():
    return Desconto()


if __name__ == "__main__":
    main()
"""


def por_nome(blocos):
    return {bloco.nome: indice for indice, bloco in enumerate(blocos) if bloco.nome}


class Blocos(unittest.TestCase):
    def setUp(self):
        self.blocos = divisao_python.blocos(FONTE)
        self.indices = por_nome(self.blocos)

    def test_os_blocos_cobrem_o_arquivo_inteiro_sem_sobrepor(self):
        self.assertEqual(self.blocos[0].inicio, 0)
        self.assertEqual(self.blocos[-1].fim, len(FONTE))
        for antes, depois in zip(self.blocos, self.blocos[1:]):
            self.assertEqual(antes.fim, depois.inicio)

    def test_quem_usa_quem(self):
        classe = self.blocos[self.indices["class Desconto"]]
        self.assertEqual(classe.usa, {self.indices["LIMITE"], self.indices["validar"]})

    def test_a_entrada_fica_no_original(self):
        self.assertTrue(self.blocos[self.indices["main"]].fica)
        self.assertFalse(self.blocos[self.indices["validar"]].fica)

    def test_quem_usa_nome_preso_tambem_fica(self):
        fonte = b"try:\n    import x\nexcept ImportError:\n    x = None\n\ndef a():\n    return x\n\ndef b():\n    return a()\n"
        blocos = divisao_python.blocos(fonte)
        indices = por_nome(blocos)
        self.assertTrue(blocos[indices["a"]].fica)
        self.assertTrue(blocos[indices["b"]].fica)

    def test_quem_escreve_em_global_anda_junto_com_a_variavel(self):
        fonte = b"N = 0\n\ndef somar():\n    global N\n    N += 1\n"
        blocos = divisao_python.blocos(fonte)
        indices = por_nome(blocos)
        self.assertIn(indices["N"], blocos[indices["somar"]].junto)

    def test_bloco_de_classe_lista_os_metodos(self):
        classe = self.blocos[self.indices["class Desconto"]]
        self.assertEqual([nome for nome, _ in classe.partes], ["aplicar"])

    def test_classes_de_teste_vao_com_o_arquivo_que_usam(self):
        teste = "class TesteDeMoeda:\n    def x(self):\n        precos.converter()\n\nclass TesteGeral:\n    pass\n"
        destinos = {"converter": "precos_moeda.py", "cupom": "precos_cupom.py"}
        self.assertEqual(divisao_python.classes_de_teste(teste.encode(), destinos), [("TesteDeMoeda", "precos_moeda.py")])


if __name__ == "__main__":
    unittest.main()
