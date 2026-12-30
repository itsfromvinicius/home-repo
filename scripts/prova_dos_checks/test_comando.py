import contextlib
import io
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.prova_dos_checks import __main__ as comando
from scripts.prova_dos_checks import agregado, comparacao
from scripts.prova_dos_checks.mutantes import CADEIA
from scripts.prova_dos_checks.test_agregado import BASE

TEXTUAL = f"""import unittest
from pathlib import Path


class T(unittest.TestCase):
    def test_texto(self):
        texto = Path(".github/workflows/freios.yml").read_text(encoding="utf-8")
        self.assertIn({CADEIA!r}, texto)
"""


class RepoDeMentira(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.raiz = Path(pasta.name)
        self.git("init", "-q")
        self.commitar(BASE, TEXTUAL)

    def git(self, *args):
        identidade = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.hooksPath=/dev/null"]
        subprocess.run(["git", "-C", str(self.raiz), *identidade, *args], check=True, capture_output=True)

    def commitar(self, workflow, textual):
        arquivos = {
            agregado.WORKFLOW: workflow,
            "scripts/__init__.py": "",
            "scripts/freios/__init__.py": "",
            "scripts/freios/test_workflows.py": textual,
        }
        for caminho, texto in arquivos.items():
            (self.raiz / caminho).parent.mkdir(parents=True, exist_ok=True)
            (self.raiz / caminho).write_text(texto, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", "x")

    def rodar(self, *argv):
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            codigo = comando.main(["--ref", "HEAD", *argv], raiz=self.raiz)
        return codigo, saida.getvalue()

    def test_le_da_referencia_e_nao_do_disco(self):
        (self.raiz / agregado.WORKFLOW).write_text("estragado", encoding="utf-8")
        codigo, saida = self.rodar()
        self.assertEqual(0, codigo, saida)
        self.assertIn("ACEITO", saida)
        self.assertIn("125 combinações de resultado executadas, 1 verdes", saida)
        self.assertIn("matriz dos outros jobs não são julgados", saida)

    def test_regressao_sai_com_1(self):
        self.commitar(BASE.replace(CADEIA, "exit 0"), TEXTUAL)
        codigo, saida = self.rodar()
        self.assertEqual(1, codigo)
        self.assertIn("REGRESSÃO", saida)
        self.assertIn("falso-verde", saida)

    def test_referencia_que_nao_existe_e_inconclusiva(self):
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            codigo = comando.main(["--ref", "nao-existe"], raiz=self.raiz)
        self.assertEqual(2, codigo)
        self.assertIn("INCONCLUSIVO: git rev-parse falhou", saida.getvalue())

    def test_workflow_ausente_ou_ilegivel_e_inconclusivo(self):
        (self.raiz / agregado.WORKFLOW).write_bytes(b"\xff")
        self.git("commit", "-q", "-am", "x")
        self.assertIn("não é UTF-8", self.rodar()[1])
        self.git("rm", "-q", agregado.WORKFLOW)
        self.git("commit", "-q", "-m", "x")
        self.assertEqual(2, self.rodar()[0])

    def test_erro_inesperado_do_verificador_nao_sai_como_regressao(self):
        with mock.patch.object(agregado, "julgar", side_effect=KeyError("x")):
            codigo, saida = self.rodar()
        self.assertEqual(2, codigo)
        self.assertIn("erro do verificador: KeyError", saida)

    def test_comparar_mostra_o_que_sobrevive_ao_teste_textual(self):
        codigo, saida = self.rodar("--comparar")
        self.assertEqual(0, codigo, saida)
        self.assertIn("| true na linha seguinte | afrouxa | passa | REGRESSÃO |", saida)
        self.assertIn("| um test por linha | legítima | reprova | ACEITO |", saida)
        self.assertIn("teste textual 8 de 10, controle 0", saida)
        self.assertIn("custo por julgamento", saida)

    def test_comparar_reprova_quando_o_controle_erra_um_mutante(self):
        parecer = agregado.Parecer(agregado.ACEITO)
        with mock.patch.object(agregado, "julgar", return_value=parecer):
            self.assertEqual(1, self.rodar("--comparar")[0])

    def test_comparar_sem_base_verde_e_inconclusivo(self):
        self.commitar(BASE, TEXTUAL + "        self.fail()\n")
        codigo, saida = self.rodar("--comparar")
        self.assertEqual(2, codigo)
        self.assertIn("já falha na cópia sem mutante", saida)

    def test_comparar_com_workflow_de_outro_formato_e_inconclusivo(self):
        self.commitar(BASE.replace(CADEIA, "true"), TEXTUAL)
        codigo, saida = self.rodar("--comparar")
        self.assertEqual(2, codigo)
        self.assertIn("não couberam", saida)

    def test_teste_textual_que_nao_termina_e_inconclusivo(self):
        estouro = subprocess.TimeoutExpired("x", 1)
        with mock.patch.object(subprocess, "run", side_effect=estouro), self.assertRaises(comparacao.Inconclusivo):
            comparacao._textual(self.raiz)


if __name__ == "__main__":
    unittest.main()
