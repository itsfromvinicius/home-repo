import sys
import unittest
from pathlib import Path

from scripts.mutar import aqui, relatorio
from scripts.mutar.apoio_de_teste_mutar import Repo

CODIGO = "def vale(a, b):\n    return a < b\n"
FRACO = "import unittest\nfrom m import vale\n\n\nclass T(unittest.TestCase):\n    def test_a(self):\n        self.assertTrue(vale(1, 2))\n"
BOM = FRACO + "        self.assertFalse(vale(2, 2))\n"


def motor_falso(pedido):
    copia, arquivo, linhas, comando = pedido.copia, pedido.arquivo, pedido.linhas, pedido.comando
    alvo = Path(copia, arquivo)
    original = alvo.read_text(encoding="utf-8")
    alvo.write_text(original.replace("a < b", "a <= b"), encoding="utf-8")
    codigo, _, _ = aqui.sem_mutante(copia, comando)
    alvo.write_text(original, encoding="utf-8")
    estado = "morto" if codigo else "vivo"
    feito = {
        "arquivo": arquivo,
        "linha": max(linhas),
        "operador": "Lt",
        "codigo": "return a < b",
        "mutacao": "return a <= b",
    }
    return 3, [feito | {"estado": estado}]


class Rodar(Repo):
    def preparar(self, teste):
        self.commitar(m="def vale(a, b):\n    return True\n", test_m=teste)
        self.escrever("m.py", CODIGO)

    def test_teste_fraco_deixa_vivo_e_o_bom_mata(self):
        self.preparar(FRACO)
        fraco = aqui.rodar(self.raiz, "HEAD", motor_falso)
        self.assertEqual([m["estado"] for m in fraco["mutantes"]], ["vivo"])
        self.assertEqual(relatorio.codigo_de_saida(fraco), 1)
        self.escrever("test_m.py", BOM)
        bom = aqui.rodar(self.raiz, "HEAD", motor_falso)
        self.assertEqual([m["estado"] for m in bom["mutantes"]], ["morto"])
        self.assertEqual(relatorio.codigo_de_saida(bom), 0)
        self.assertEqual((bom["arquivos"][0]["no_arquivo"], bom["arquivos"][0]["nas_linhas"]), (3, 1))

    def test_interrompido_no_meio_o_worktree_fica_igual(self):
        self.preparar(BOM)
        antes = self.git("status", "--porcelain")
        copias = []

        def interrompe(pedido):
            copias.append(pedido.copia)
            Path(pedido.copia, pedido.arquivo).write_text("estragado", encoding="utf-8")
            raise KeyboardInterrupt

        self.assertRaises(KeyboardInterrupt, aqui.rodar, self.raiz, "HEAD", interrompe)
        self.assertEqual((self.raiz / "m.py").read_text(encoding="utf-8"), CODIGO)
        self.assertEqual(self.git("status", "--porcelain"), antes)
        self.assertFalse(copias[0].exists())

    def test_teste_que_ja_falha_reprova_antes_de_mutar(self):
        self.preparar(BOM.replace("assertTrue", "assertFalse"))
        dados = aqui.rodar(self.raiz, "HEAD", self.fail)
        self.assertIn("os testes de m.py falham sem mutante", dados["problemas"][0])

    def test_ferramenta_que_falha_reprova(self):
        self.preparar(BOM)

        def quebra(*_):
            raise OSError("sem cosmic-ray")

        dados = aqui.rodar(self.raiz, "HEAD", quebra)
        self.assertIn("a ferramenta falhou em m.py: sem cosmic-ray", dados["problemas"])

    def test_codigo_que_nenhum_teste_importa(self):
        self.commitar(m="x = 1\n")
        self.escrever("m.py", "x = 2\n")
        dados = aqui.rodar(self.raiz, "HEAD", self.fail)
        self.assertEqual(dados["problemas"], ["nenhum teste importa o código mudado em m.py"])

    def test_so_texto_e_teste_nao_mutam(self):
        self.commitar(m="x = 1\n")
        self.escrever("LEIA.md", "oi\n")
        self.escrever("test_m.py", BOM)
        self.escrever("a.sh", "true\n")
        dados = aqui.rodar(self.raiz, "HEAD", self.fail)
        self.assertEqual((dados["arquivos"], dados["problemas"], dados["nao_conferidos"]), ([], [], ["a.sh"]))

    def test_copia_leva_o_nao_commitado_e_deixa_o_ignorado(self):
        self.commitar(m="x = 1\n")
        self.escrever(".gitignore", "segredo.txt\n")
        self.escrever("segredo.txt", "s")
        self.escrever("novo.py", "y = 1\n")
        destino = self.pasta / "copia"
        aqui.copiar(self.raiz, destino)
        self.assertTrue((destino / "novo.py").exists())
        self.assertFalse((destino / "segredo.txt").exists())

    def test_comando_por_linguagem(self):
        comando = aqui.comando_dos_testes(["a/test_x.py", "a/x.test.mjs"], python="py")
        self.assertEqual(comando, "py -B -m unittest -f a/test_x.py && node --test a/x.test.mjs")
        self.assertIn(sys.executable, aqui.comando_dos_testes(["test_x.py"]))


if __name__ == "__main__":
    unittest.main()
