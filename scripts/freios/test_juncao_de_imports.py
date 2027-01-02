import subprocess
import unittest
from pathlib import Path
from unittest import mock

from scripts.freios import test_sim_herdado as base
from scripts.freios.prova_da_fabrica import EMAIL_DA_FABRICA

INICIO = "from p import a, b\n\n\ndef usa():\n    return 1\n"
DA_PR = INICIO.replace("a, b", "a, b, novo_da_pr")
DA_MAIN = INICIO.replace("a, b", "a, b, novo_da_main")
JUNTOS = "from p import a, b, novo_da_main\nfrom p import novo_da_pr\n\n\ndef usa():\n    return 1\n"


class ConflitoDeImport(unittest.TestCase):
    git = base.Repositorio.git
    commit = base.Repositorio.commit
    herdar = base.Repositorio.herdar
    vale = base.Repositorio.vale

    def setUp(self):
        base.Repositorio.setUp(self)
        self.git("switch", "-q", "main")
        self.commit(INICIO, "modulo.py")
        self.git("switch", "-q", "ramo")
        self.git("merge", "-q", "--no-ff", "--no-edit", "main")
        self.assinado = self.commit(DA_PR, "modulo.py")
        self.git("switch", "-q", "main")
        self.commit(DA_MAIN, "modulo.py")
        self.git("update-ref", "refs/remotes/origin/main", "main")
        self.git("switch", "-q", "ramo")

    def resolver(self, texto, email=EMAIL_DA_FABRICA, extra=None):
        with self.assertRaises(subprocess.CalledProcessError):
            self.git("merge", "-q", "--no-ff", "--no-commit", "main")
        Path(self.pasta, "modulo.py").write_text(texto, encoding="utf-8")
        if extra:
            Path(self.pasta, extra).write_text("ajuste", encoding="utf-8")
            self.git("add", extra)
        self.git("add", "modulo.py")
        quem = {"GIT_AUTHOR_EMAIL": email, "GIT_COMMITTER_EMAIL": email}
        with mock.patch.dict("os.environ", quem):
            self.git("-c", "user.name=t", "commit", "-q", "-m", "junção")
        return self.git("rev-parse", "HEAD")

    def test_fabrica_que_so_junta_imports_mantem_o_sim(self):
        self.assertTrue(self.vale(self.herdar(self.resolver(JUNTOS))))

    def test_resolucao_que_muda_o_que_a_pr_faz_derruba_o_sim(self):
        casos = {
            "código": JUNTOS.replace("return 1", "return 2"),
            "import da PR sumiu": DA_MAIN,
            "import da main sumiu": DA_PR,
            "import a mais": JUNTOS.replace("a, b,", "a, b, c,"),
            "não é Python": JUNTOS + "def (\n",
        }
        for caso, texto in casos.items():
            with self.subTest(caso):
                self.assertFalse(self.vale(self.herdar(self.resolver(texto))))
                self.git("reset", "-q", "--hard", self.assinado)

    def test_conflito_fora_de_python_derruba_mesmo_com_cara_de_import(self):
        self.git("mv", "modulo.py", "modulo.txt")
        self.git("commit", "-q", "-m", "texto")
        self.assinado = self.git("rev-parse", "HEAD")
        with self.assertRaises(subprocess.CalledProcessError):
            self.git("merge", "-q", "--no-ff", "--no-commit", "main")
        Path(self.pasta, "modulo.txt").write_text(JUNTOS, encoding="utf-8")
        self.git("add", "modulo.txt")
        with mock.patch.dict("os.environ", GIT_AUTHOR_EMAIL=EMAIL_DA_FABRICA, GIT_COMMITTER_EMAIL=EMAIL_DA_FABRICA):
            self.git("commit", "-q", "-m", "junção")
        self.assertFalse(self.vale(self.herdar(self.git("rev-parse", "HEAD"))))

    def test_ajuste_fora_do_conflito_derruba(self):
        self.assertFalse(self.vale(self.herdar(self.resolver(JUNTOS, extra="proposta.txt"))))

    def test_resolucao_de_quem_nao_e_a_fabrica_derruba(self):
        self.assertFalse(self.vale(self.herdar(self.resolver(JUNTOS, email="pessoa@example.org"))))


if __name__ == "__main__":
    unittest.main()
