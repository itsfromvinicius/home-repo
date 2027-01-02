import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.fabrica import atualiza_git as arvore
from scripts.fabrica import atualiza_prova as prova
from scripts.freios.registro_da_pr import grave

TESTE = "import unittest\n\nimport a\n\n\nclass T(unittest.TestCase):\n    def test_soma(self):\n        self.assertEqual(a.{}(), {})\n"


class Prova(unittest.TestCase):
    def setUp(self):
        pasta = self.enterContext(tempfile.TemporaryDirectory())
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(pasta)
        arvore.git("init", "-q", "-b", "main")
        arvore.git("config", "user.name", "Teste")
        arvore.git("config", "user.email", "teste@example.org")
        self.commit({"a.py": "def um():\n    return 1\n", "outro.py": "x = 0\n"})
        arvore.git("checkout", "-qb", "pr")
        self.head = self.commit({"a.py": "def um():\n    return 2\n", "test_a.py": TESTE.format("um", 2)})
        arvore.git("checkout", "-q", "main")
        self.base = self.commit({"outro.py": "x = 1\n"})

    def commit(self, arquivos):
        for nome, texto in arquivos.items():
            if texto is None:
                arvore.git("rm", "-qf", nome)
                continue
            Path(nome).parent.mkdir(parents=True, exist_ok=True)
            Path(nome).write_text(texto, encoding="utf-8")
            arvore.git("add", nome)
        arvore.git("commit", "-qm", "muda")
        return arvore.git("rev-parse", "HEAD")

    def juntar(self, arquivos=None):
        arvore.git("checkout", "-q", "--detach", self.head)
        arvore.git("merge", "-q", "--no-ff", "--no-commit", self.base)
        return self.commit(arquivos or {})

    def provar(self, novo):
        with prova.Copias() as copias:
            quebrados = prova.quebrados_pela_juncao(copias, self.head, self.base, novo)
            return quebrados, prova.provar(copias, self.head, self.base, novo)

    def test_mudanca_que_so_trocou_de_lugar_nao_e_codigo_novo(self):
        novo = self.juntar({"a.py": None, "b.py": "def um():\n    return 2\n"})
        self.assertEqual(prova.codigo_novo(self.head, self.base, novo), [])

    def perdida(self, novo):
        return prova.mudanca_perdida(self.head, self.base, novo)

    def test_mudanca_da_pr_que_sumiu_na_juncao_e_perdida(self):
        self.assertTrue(hasattr(prova, "mudanca_perdida"), "ninguém nota a mudança da PR que sumiu")
        novo = self.juntar({"a.py": "def um():\n    return 1\n", "test_a.py": None})
        self.assertEqual(prova.codigo_novo(self.head, self.base, novo), [])
        self.assertEqual(self.perdida(novo), ["a.py", "test_a.py"])

    def test_mudanca_inteira_ou_movida_nao_e_perdida(self):
        movida = {"a.py": None, "b.py": "def um():\n    return 2\n"}
        for arquivos in ({}, movida):
            with self.subTest(arquivos=arquivos):
                self.assertEqual(self.perdida(self.juntar(arquivos)), [])

    def test_mudanca_que_a_main_ja_trazia_nao_e_perdida(self):
        arvore.git("checkout", "-q", "main")
        self.base = self.commit({"a.py": "def um():\n    return 2\n"})
        self.assertEqual(self.perdida(self.juntar()), [])

    def test_codigo_novo_sem_teste_que_o_prove_nao_passa(self):
        novo = self.juntar({"c.py": "def dois():\n    return 2\n"})
        self.assertEqual(prova.codigo_novo(self.head, self.base, novo), ["c.py"])
        self.assertEqual(self.provar(novo), ([], prova.SEM_PROVA))

    def test_linha_que_so_mudou_de_recuo_e_codigo_novo_salvo_se_a_pr_ja_a_recuava(self):
        dentro = "def tres():\n    if x:\n        x()\n        return 9\n"
        arvore.git("checkout", "-q", "main")
        self.base = self.commit({"outro.py": dentro})
        recuada = self.juntar({"outro.py": dentro.replace("        return", "    return")})
        self.assertEqual(prova.codigo_novo(self.head, self.base, recuada), ["outro.py"])
        self.assertEqual(prova.codigo_novo(recuada, self.base, recuada), [])

    def test_linha_que_troca_de_ordem_no_mesmo_recuo_so_trocou_de_lugar(self):
        arvore.git("checkout", "-q", "main")
        self.base = self.commit({"outro.py": "x = 1\ny = 2\n"})
        self.assertEqual(prova.codigo_novo(self.head, self.base, self.juntar({"outro.py": "y = 2\nx = 1\n"})), [])

    def test_recuo_que_muda_junto_com_o_arquivo_so_trocou_de_lugar(self):
        novo = self.juntar({"a.py": None, "b.py": "    def um():\n        return 2\n"})
        self.assertEqual(prova.codigo_novo(self.head, self.base, novo), [])

    def test_codigo_novo_no_arquivo_em_conflito_nao_se_prova_pelos_marcadores(self):
        arvore.git("checkout", "-q", "main")
        self.base = self.commit({"a.py": "def um():\n    return 5\n"})
        arvore.git("checkout", "-q", "--detach", self.head)
        arvore.rodar("merge", "--no-commit", self.base)
        novo = self.commit({"a.py": "def um():\n    return 1 + 1\n"})
        self.assertEqual(self.provar(novo), ([], prova.SEM_PROVA))

    def test_codigo_que_o_git_trata_como_binario_tambem_e_novo(self):
        casos = {
            "com nulo": {"c.py": "x = '\0'\nmal()\n"},
            "por atributo": {".gitattributes": "*.py -diff\n", "c.py": "mal()\n"},
        }
        for nome, arquivos in casos.items():
            with self.subTest(nome=nome):
                novo = self.juntar(arquivos)
                self.assertIn("c.py", prova.codigo_novo(self.head, self.base, novo))
                self.assertEqual(self.provar(novo), ([], prova.SEM_PROVA))

    def test_codigo_novo_com_teste_que_falha_sem_ele_passa(self):
        teste = TESTE.format("um", 2).replace("import a\n", "import a\nimport c\n")
        teste += "        self.assertEqual(c.dois(), 2)\n"
        novo = self.juntar({"c.py": "def dois():\n    return 2\n", "test_a.py": teste})
        self.assertEqual(self.provar(novo), ([], prova.PROVADA))

    def test_juncao_sem_codigo_novo_dispensa_a_prova(self):
        self.assertEqual(self.provar(self.juntar()), ([], prova.DISPENSADA))

    def test_teste_que_a_juncao_quebrou_segura_a_publicacao(self):
        novo = self.juntar({"a.py": "def um():\n    return 3\n"})
        self.assertEqual(self.provar(novo)[0], ["test_a.py"])

    def test_teste_de_outro_nome_que_alcanca_o_arquivo_tambem_roda(self):
        arvore.git("checkout", "-q", "main")
        parte = TESTE.replace("import a\n", "import k\n").replace("a.{}", "k.{}").format("um", 1)
        self.base = self.commit({"k.py": "def um():\n    return 1\n", "test_k_parte.py": parte})
        novo = self.juntar({"k.py": "def um():\n    return 3\n"})
        self.assertEqual(self.provar(novo)[0], ["test_k_parte.py"])

    def test_ambiente_da_fabrica_nao_chega_aos_testes(self):
        corpo = "import os\nimport unittest\n\n\nclass T(unittest.TestCase):\n    def test_limpo(self):\n"
        corpo += "        self.assertFalse([n for n in os.environ if n.startswith(('FABRICA_', 'GITHUB_'))])\n"
        Path("test_limpo.py").write_text(corpo, encoding="utf-8")
        with patch.dict(os.environ, {"FABRICA_AMBIENTE": "fabrica", "GITHUB_OUTPUT": "saida"}):
            self.assertTrue(prova.passa(Path.cwd(), "test_limpo.py"))

    def test_pr_so_passa_a_pedir_o_sim_quando_a_juncao_mexe_em_protegido(self):
        protegidos = {"scripts/freios/x.py": "x = 1\n", ".github/workflows/x.yml": "on: push\n"}
        for arquivos, pede in (({}, False), (protegidos, True)):
            with self.subTest(pede=pede):
                novo = self.juntar(arquivos)
                nomes = arvore.lista_z("diff", "--name-only", self.base, novo)
                self.assertEqual(grave(nomes), pede)

    def test_documento_solto_nao_e_codigo_e_instrucao_e(self):
        self.assertFalse(prova.e_codigo("docs/x.md"))
        self.assertFalse(prova.e_codigo("fontes/OFL.txt"))
        regras = ("AGENTS.md", "CODING_STANDARDS.md", "scripts/freios/requirements.txt")
        for nome in (*regras, ".sandcastle/p/prompt.md", "a.py", ".githooks/pre-commit"):
            self.assertTrue(prova.e_codigo(nome), nome)

    def test_saida_do_job_diz_o_veredito(self):
        self.juntar()
        arvore.git("bundle", "create", "pacote", "HEAD", f"^{self.head}", f"^{self.base}")
        ambiente = {"HEAD_SHA": self.head, "BASE_SHA": self.base, "PACOTE": "pacote", "GITHUB_OUTPUT": "saida"}
        with patch.dict(os.environ, ambiente):
            prova.main()
        self.assertEqual(Path("saida").read_text(encoding="utf-8"), "prova=dispensada\n")


if __name__ == "__main__":
    unittest.main()
