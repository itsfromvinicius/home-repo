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

    arquivo = "modulo.py"

    def setUp(self):
        base.Repositorio.setUp(self)
        self.git("switch", "-q", "main")
        self.commit(INICIO, self.arquivo)
        self.git("switch", "-q", "ramo")
        self.git("merge", "-q", "--no-ff", "--no-edit", "main")
        self.assinado = self.commit(DA_PR, self.arquivo)
        self.git("switch", "-q", "main")
        self.commit(DA_MAIN, self.arquivo)
        self.git("update-ref", "refs/remotes/origin/main", "main")
        self.git("switch", "-q", "ramo")

    def resolver(self, texto, email=EMAIL_DA_FABRICA, extra=None):
        with self.assertRaises(subprocess.CalledProcessError):
            self.git("merge", "-q", "--no-ff", "--no-commit", "main")
        Path(self.pasta, self.arquivo).write_text(texto, encoding="utf-8")
        if extra:
            Path(self.pasta, extra).write_text("ajuste", encoding="utf-8")
            self.git("add", extra)
        self.git("add", self.arquivo)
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
            "outra codificação": "# coding: latin-1\n" + JUNTOS,
            "não é Python": JUNTOS + "def (\n",
        }
        for caso, texto in casos.items():
            with self.subTest(caso):
                self.assertFalse(self.vale(self.herdar(self.resolver(texto))))
                self.git("reset", "-q", "--hard", self.assinado)

    def test_ajuste_fora_do_conflito_derruba(self):
        self.assertFalse(self.vale(self.herdar(self.resolver(JUNTOS, extra="proposta.txt"))))

    def test_resolucao_de_quem_nao_e_a_fabrica_derruba(self):
        self.assertFalse(self.vale(self.herdar(self.resolver(JUNTOS, email="pessoa@example.org"))))


class MesmoNomeDosDoisLados(unittest.TestCase):
    arquivo = "modulo.py"
    git = base.Repositorio.git
    commit = base.Repositorio.commit
    herdar = base.Repositorio.herdar
    vale = base.Repositorio.vale
    resolver = ConflitoDeImport.resolver

    def setUp(self):
        da_pr = mock.patch.dict(globals(), DA_PR="from q import novo\n" + INICIO)
        da_main = mock.patch.dict(globals(), DA_MAIN="from r import novo\n" + INICIO)
        with da_pr, da_main:
            ConflitoDeImport.setUp(self)

    def test_um_import_que_esconde_o_outro_derruba_o_sim(self):
        juntos = "from r import novo\nfrom q import novo\n" + INICIO
        self.assertFalse(self.vale(self.herdar(self.resolver(juntos))))


class ConflitoForaDePython(unittest.TestCase):
    arquivo = "modulo.txt"
    git = base.Repositorio.git
    commit = base.Repositorio.commit
    herdar = base.Repositorio.herdar
    vale = base.Repositorio.vale
    setUp = ConflitoDeImport.setUp
    resolver = ConflitoDeImport.resolver

    def test_derruba_o_sim_mesmo_com_cara_de_import(self):
        self.assertFalse(self.vale(self.herdar(self.resolver(JUNTOS))))


class ConflitoDeLista(unittest.TestCase):
    arquivo = "scripts/lista.py"
    antes = 'NOMES = [\n    "um",\n]\n'
    git = base.Repositorio.git
    herdar = base.Repositorio.herdar
    vale = base.Repositorio.vale
    resolver = ConflitoDeImport.resolver

    def commit(self, texto, arquivo):
        Path(self.pasta, arquivo).parent.mkdir(exist_ok=True)
        return base.Repositorio.commit(self, texto, arquivo)

    def montar(self, arquivo):
        self.arquivo = arquivo
        base.Repositorio.setUp(self)
        self.git("switch", "-q", "main")
        self.commit(self.antes, arquivo)
        self.git("switch", "-q", "ramo")
        self.git("merge", "-q", "--no-ff", "--no-edit", "main")
        self.assinado = self.commit(self.com("da_pr"), arquivo)
        self.git("switch", "-q", "main")
        self.commit(self.com("da_main"), arquivo)
        self.git("update-ref", "refs/remotes/origin/main", "main")
        self.git("switch", "-q", "ramo")

    def com(self, *nomes):
        return self.antes.replace("]", "".join(f'    "{nome}",\n' for nome in nomes) + "]")

    def mantem(self, *nomes, **campos):
        return self.vale(self.herdar(self.resolver(self.com(*nomes), **campos)))

    def test_lista_somada_pela_fabrica_mantem_o_sim(self):
        self.montar(self.arquivo)
        self.assertTrue(self.mantem("da_main", "da_pr"))

    def test_lista_com_item_a_mais_a_menos_ou_de_outra_pessoa_derruba(self):
        self.montar(self.arquivo)
        for nomes in (("da_main",), ("da_pr",), ("da_main", "da_pr", "extra")):
            with self.subTest(nomes):
                self.assertFalse(self.mantem(*nomes))
                self.git("reset", "-q", "--hard", self.assinado)
        self.assertFalse(self.mantem("da_main", "da_pr", email="pessoa@example.org"))

    def test_lista_fora_de_scripts_ou_que_nao_e_codigo_derruba(self):
        for arquivo in ("config/lista.py", "scripts/lista.txt"):
            with self.subTest(arquivo):
                self.montar(arquivo)
                self.assertFalse(self.mantem("da_main", "da_pr"))


if __name__ == "__main__":
    unittest.main()
