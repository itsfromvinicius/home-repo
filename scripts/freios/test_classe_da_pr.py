import re
import unittest

from scripts.fabrica import porta
from scripts.freios import classe_da_pr
from scripts.freios import test_entrega_do_dono as entrega
from scripts.freios.classe_da_pr import SO_DOCUMENTO, SO_TESTE, classe_leve, heads_equivalentes
from scripts.freios.registro_da_pr import CAMINHOS_SENSIVEIS, Pr, conferir, pr_lida


TESTE = "scripts/video/test_corte.py"
CODIGO = "scripts/video/corte.py"
CABECA = "import unittest\n\n\nclass Corte(unittest.TestCase):\n"
UM = "    def test_um(self):\n        self.assertEqual(1 + 1, 2)\n        self.assertTrue(True)\n"
DOIS = "\n    def test_dois(self):\n        self.assertEqual(2 + 2, 4)\n"
CONSERTO = "conserto de até 50 linhas"
CORPO = "Atenção: BAIXA\n\nCategoria: conserto\n\nSem issue\n\n**Door:** two-way: git revert basta.\n"


def linhas(quantas, nome="a"):
    return "".join(f"{nome}{n} = {n}\n" for n in range(quantas))


class ComRepositorio(unittest.TestCase):
    git, guardar = entrega.Entrega.git, entrega.Entrega.guardar

    def setUp(self):
        entrega.Entrega.setUp(self)
        self.main(
            {
                "docs/guia.md": "guia\n",
                CODIGO: linhas(200),
                TESTE: CABECA + UM + DOIS,
                "scripts/coletor/x.py": "a = 1\n",
            }
        )

    def main(self, arquivos):
        atual = self.git("rev-parse", "--abbrev-ref", "HEAD")
        self.git("checkout", "-q", "main")
        self.base = self.guardar(arquivos)
        self.git("update-ref", "refs/remotes/origin/main", self.base)
        self.git("checkout", "-q", atual)
        return self.base

    def ramo(self, arquivos):
        self.git("checkout", "-q", "-B", "ramo", "origin/main")
        return self.guardar(arquivos)

    def classe(self, arquivos):
        return classe_leve("main", self.ramo(arquivos), str(self.raiz))


class TesteDaClasse(ComRepositorio):
    def test_documento_novo_mudado_e_apagado(self):
        self.assertEqual(
            self.classe({"docs/guia.md": None, "docs/outro.md": "b\n", "docs/novo.md": "c\n"}), SO_DOCUMENTO
        )

    def test_documento_que_manda_em_agente_vai_ao_revisor(self):
        for nome in (
            "AGENTS.md",
            "docs/AGENTS.md",
            "docs/CODING_STANDARDS.md",
            "docs/agents/x.md",
            "docs/chefes/x.md",
            "README.md",
            "docs/x.py",
        ):
            with self.subTest(nome):
                self.assertIsNone(self.classe({nome: "x\n"}))

    def test_atalho_no_lugar_de_documento_vai_ao_revisor(self):
        self.assertIsNone(self.classe({"docs/atalho.md": self.raiz / "AGENTS.md"}))

    def test_so_teste(self):
        self.assertEqual(self.classe({TESTE: CABECA + UM + DOIS + DOIS.replace("dois", "tres")}), SO_TESTE)
        self.assertEqual(self.classe({"scripts/video/test_novo.py": CABECA + UM}), SO_TESTE)

    def test_burlas_do_teste_vao_ao_revisor(self):
        burlas = {
            "asserção a menos": UM.replace("        self.assertTrue(True)\n", "") + DOIS,
            "asserção trocada": UM.replace("1 + 1, 2", "1, 1") + DOIS,
            "teste apagado": UM,
            "teste pulado": "    @unittest.skip('x')\n" + UM + DOIS,
            "pulo por dentro": UM.replace("(self):\n", "(self):\n        self.skipTest('x')\n") + DOIS,
            "saída antes": UM.replace("(self):\n", "(self):\n        return\n") + DOIS,
            "nome repetido": UM + DOIS + DOIS,
            "teste vazio": UM + DOIS + "\n    def test_nada(self):\n        pass\n",
            "não roda": UM + DOIS + "\n    def run(self, result=None):\n        pass\n",
            "quebrado": UM + "    def (",
        }
        for nome, corpo in burlas.items():
            with self.subTest(nome):
                self.assertIsNone(self.classe({TESTE: CABECA + corpo}))
        self.assertIsNone(self.classe({TESTE: None}))
        self.assertIsNone(self.classe({TESTE: (CABECA + UM + DOIS).replace("unittest.TestCase", "object")}))

    def test_conserto_para_em_50_linhas(self):
        self.assertEqual(self.classe({CODIGO: linhas(200) + linhas(50, "b")}), CONSERTO)
        self.assertIsNone(self.classe({CODIGO: linhas(200) + linhas(51, "b")}))
        self.assertIsNone(
            self.classe({CODIGO: linhas(200) + linhas(40, "b"), TESTE: CABECA + UM + DOIS + linhas(11, "c")})
        )

    def test_conserto_nao_leva_arquivo_novo_nem_teste_mais_fraco(self):
        self.assertIsNone(self.classe({CODIGO: linhas(201), "scripts/video/novo.py": "a = 1\n"}))
        self.assertIsNone(self.classe({CODIGO: linhas(201), TESTE: CABECA + UM}))
        self.assertIsNone(self.classe({CODIGO: None}))

    def test_fora_do_livre_vai_ao_revisor(self):
        for nome in (
            "scripts/coletor/x.py",
            "scripts/crew_fila.py",
            "scripts/freios/x.py",
            ".github/workflows/x.yml",
            "scripts/nova/x.py",
        ):
            with self.subTest(nome):
                self.assertIsNone(self.classe({nome: "a = 2\n"}))
                self.assertIsNone(self.classe({nome: "a = 2\n", CODIGO: linhas(201)}))

    def test_nada_sensivel_da_lista_da_porta_e_livre(self):
        for caminho in (*porta.PUBLICAM, *porta.GUARDAM_SEGREDO, *CAMINHOS_SENSIVEIS):
            self.assertFalse(classe_da_pr.eh_livre(caminho) or classe_da_pr.eh_documento(caminho), caminho)

    def test_so_vale_para_a_main_e_sem_conflito(self):
        head = self.ramo({"docs/guia.md": "meu\n"})
        self.assertIsNone(classe_leve("outra", head, str(self.raiz)))
        self.main({"docs/guia.md": "deles\n"})
        self.assertIsNone(classe_leve("main", head, str(self.raiz)))

    def test_mudanca_escondida_numa_juncao_aparece(self):
        self.ramo({"docs/guia.md": "meu\n"})
        self.main({"scripts/coletor/x.py": "a = 2\n"})
        self.git("merge", "-q", "--no-commit", "origin/main")
        head = self.guardar({"scripts/coletor/x.py": "a = 1\n"})
        self.assertIsNone(classe_leve("main", head, str(self.raiz)))


class TesteDaJuncao(ComRepositorio):
    def setUp(self):
        super().setUp()
        self.revisado = self.ramo({"scripts/coletor/x.py": "a = 1\nb = 2\n"})

    def juntar(self, *depois):
        self.main({"docs/deles.md": f"{len(depois)}\n"})
        self.git("merge", "-q", "--no-commit", "--no-ff", "origin/main")
        return self.guardar(*(depois or ({},)))

    def registro(self, head, veredito="CLEAN", risco="BAIXA"):
        return f"Veredito: {veredito}\nHead: {head}\nAutor: um\nRevisor: outro\nRisco: {risco}\n"

    def passa(self, head, *registros, corpo=CORPO):
        dados = {"corpo": corpo, "head": head, "base": "main", "registros": list(registros), "arquivos": []}
        return conferir(pr_lida(dados, "dono/repo", str(self.raiz)))[0]

    def test_clean_anterior_vale_na_juncao_limpa(self):
        head = self.juntar()
        self.assertEqual(heads_equivalentes("main", head, str(self.raiz)), [self.revisado])
        self.assertTrue(self.passa(head, self.registro(self.revisado)))
        self.assertFalse(self.passa(head))

    def test_mudanca_escondida_na_juncao_pede_revisao(self):
        head = self.juntar({CODIGO: "a = 3\n"})
        self.assertEqual(heads_equivalentes("main", head, str(self.raiz)), [])
        self.assertFalse(self.passa(head, self.registro(self.revisado)))

    def test_juntar_outro_ramo_que_nao_e_a_main_pede_revisao(self):
        self.git("checkout", "-q", "-b", "outro", "origin/main")
        self.guardar({"docs/dele.md": "x\n"})
        self.git("checkout", "-q", "ramo")
        self.git("merge", "-q", "--no-ff", "-m", "x", "outro")
        self.assertEqual(heads_equivalentes("main", self.git("rev-parse", "HEAD"), str(self.raiz)), [])

    def test_reprovacao_e_risco_acompanham_a_juncao(self):
        head = self.juntar()
        self.assertFalse(self.passa(head, self.registro(self.revisado, "FINDINGS")))
        self.assertFalse(self.passa(head, self.registro(self.revisado, risco="ALTA")))


class TesteDoRegistro(unittest.TestCase):
    HEAD = "a" * 40

    def conferir(self, corpo=CORPO, classe=CONSERTO, **campos):
        return conferir(Pr(corpo=corpo, head=self.HEAD, classe=classe, **campos))

    def test_leve_entra_sem_revisor(self):
        passou, texto = self.conferir()
        self.assertTrue(passou)
        self.assertRegex(texto, "esta entra sozinha")

    def test_volta_ao_caminho_normal(self):
        reprovou = f"Veredito: FINDINGS\nHead: {self.HEAD}\nAutor: um\nRevisor: outro\nRisco: BAIXA\n"
        casos = {
            "sem classe": {"classe": None},
            "one-way": {"corpo": CORPO.replace("two-way: git revert basta.", "one-way")},
            "conserto sem porta": {"corpo": re.sub(r"\*\*Door.*", "", CORPO)},
            "atenção alta": {"corpo": CORPO.replace("BAIXA", "ALTA")},
            "caminho sensível": {"arquivos": [".github/x.yml"]},
            "revisor reprovou": {"registros": [reprovou]},
        }
        for nome, campos in casos.items():
            with self.subTest(nome):
                self.assertFalse(self.conferir(**campos)[0])

    def test_documento_nao_precisa_de_porta(self):
        self.assertTrue(self.conferir(re.sub(r"\*\*Door.*", "", CORPO), SO_DOCUMENTO)[0])


if __name__ == "__main__":
    unittest.main()
