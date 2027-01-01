import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PROGRAMA = Path(__file__).with_name("executar_caso.py")
MODULO = """import unittest
from scripts.vizinho import VALOR


class Conta(unittest.TestCase):
    def test_passa(self):
        self.assertEqual(1, VALOR)

    def test_falha(self):
        self.assertEqual(2, VALOR)
"""


class DoRepositorio(unittest.TestCase):
    def setUp(self):
        self.raiz = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.raiz / "scripts").mkdir()
        (self.raiz / "scripts/vizinho.py").write_text("VALOR = 1\n", encoding="utf-8")
        (self.raiz / "scripts/test_conta.py").write_text(MODULO, encoding="utf-8")

    def rodar(self, *nomes, fonte=""):
        recibo = self.raiz / "recibo.json"
        recibo.unlink(missing_ok=True)
        comando = [sys.executable, "-I", "-B", str(PROGRAMA), str(recibo), *nomes]
        feito = subprocess.run(comando, cwd=self.raiz, input=fonte, text=True, capture_output=True, check=False)
        return feito.returncode, json.loads(recibo.read_text(encoding="utf-8")) if recibo.exists() else None

    def test_mede_um_teste_do_repositorio_pelo_nome(self):
        for nome, codigo in (("test_passa", 10), ("test_falha", 11)):
            with self.subTest(nome):
                self.assertEqual((codigo, ["Conta", nome, codigo]), self.rodar(f"scripts.test_conta.Conta.{nome}"))

    def test_classe_inteira_ou_nome_que_nao_existe_nao_mede(self):
        for nome in ("scripts.test_conta.Conta", "scripts.test_conta", "scripts.vizinho"):
            with self.subTest(nome):
                self.assertEqual((2, None), self.rodar(nome))
        self.assertEqual(2, self.rodar("scripts.nada.Conta.test_x")[0])

    def test_sem_nome_le_o_caso_da_entrada(self):
        fonte = MODULO.partition("    def test_falha")[0]
        self.assertEqual((10, ["Conta", "test_passa", 10]), self.rodar(fonte=fonte))


if __name__ == "__main__":
    unittest.main()
