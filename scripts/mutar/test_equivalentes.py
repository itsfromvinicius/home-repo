import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.mutar import aqui, relatorio

RAIZ = Path(__file__).parents[2]


def entrada(arquivo="a.py", **troca):
    return {"arquivo": arquivo, "codigo": "if a < b:", "mutacao": "if a <= b:", "motivo": "dá igual"} | troca


class Equivalentes(unittest.TestCase):
    def setUp(self):
        self.raiz = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.antigo = self.raiz / aqui.EQUIVALENTES
        self.pasta = self.antigo.with_suffix("")
        self.pasta.mkdir(parents=True)

    def escrever(self, arquivo, *entradas):
        arquivo.write_text(json.dumps(list(entradas), indent=2), encoding="utf-8")

    def na_pasta(self, nome, *entradas):
        self.escrever(self.pasta / nome, *entradas)

    def ler(self):
        return relatorio.ler_equivalentes(self.antigo)

    def git(self, *args):
        opcoes = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.hooksPath=/dev/null"]
        return subprocess.check_output(["git", *opcoes, *args], cwd=self.raiz, text=True, stderr=subprocess.STDOUT)

    def gravar(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "x")

    def test_soma_o_arquivo_antigo_e_a_pasta(self):
        self.escrever(self.antigo, entrada("velho.py"))
        self.na_pasta("x__a.py.json", entrada("x/a.py"))
        self.na_pasta("b.py.json", entrada("b.py"))
        boas, ruins = self.ler()
        self.assertEqual(sorted(e["arquivo"] for e in boas), ["b.py", "velho.py", "x/a.py"])
        self.assertEqual(ruins, [])

    def test_pasta_vale_sem_o_arquivo_antigo(self):
        self.na_pasta("a.py.json", entrada())
        self.assertEqual(self.ler(), ([entrada()], []))

    def test_entrada_repetida_e_recusada_e_entra_uma_vez_so(self):
        self.escrever(self.antigo, entrada())
        self.na_pasta("a.py.json", entrada(codigo="  if a < b:", motivo="outro"))
        boas, ruins = self.ler()
        self.assertEqual(boas, [entrada()])
        self.assertEqual(ruins, ["a.py.json, entrada 1: repetida"])

    def test_pasta_reprova_o_que_o_arquivo_antigo_reprova(self):
        self.na_pasta("a.py.json", entrada(motivo=" "))
        self.na_pasta("b.py.json")
        (self.pasta / "c.py.json").write_text("{", encoding="utf-8")
        (self.pasta / "d.py.json").write_text("{}", encoding="utf-8")
        boas, ruins = self.ler()
        self.assertEqual(boas, [])
        self.assertEqual(ruins[0], "a.py.json, entrada 1: vazio ou ausente: motivo")
        self.assertIn("c.py.json não é JSON", ruins[1])
        self.assertIn("d.py.json tem de ser uma lista", ruins[2])
        self.assertEqual(len(ruins), 3)

    def test_mutacao_vazia_nao_perdoa_outro_campo_nem_espaco(self):
        casos = (
            entrada(mutacao="", motivo=" "),
            entrada(mutacao="", arquivo=""),
            entrada(mutacao="  "),
            entrada(mutacao=None),
        )
        for caso in casos:
            with self.subTest(caso=caso):
                self.escrever(self.antigo, caso)
                boas, ruins = self.ler()
                self.assertEqual((boas, len(ruins)), ([], 1))

    def test_entrada_no_arquivo_de_outro_codigo_e_recusada(self):
        for nome in ("b.py.json", "z.py.json"):
            with self.subTest(nome=nome):
                self.na_pasta(nome, entrada("x/a.py"))
                self.assertEqual(self.ler(), ([], [f"{nome}, entrada 1: o lugar dela é x__a.py.json"]))
                (self.pasta / nome).unlink()

    def test_duas_branches_aceitam_mutantes_sem_conflito(self):
        self.git("init", "-qb", "main")
        self.na_pasta("velho.py.json", entrada("velho.py"))
        self.gravar()
        for ramo, arquivo in (("uma", "x/a.py"), ("outra", "x/b.py")):
            self.git("checkout", "-qb", ramo, "main")
            relatorio.lugar_do_equivalente(self.pasta, arquivo).write_text(
                json.dumps([entrada(arquivo)]), encoding="utf-8"
            )
            self.gravar()
        self.git("merge", "-q", "--no-edit", "uma")
        boas, ruins = self.ler()
        self.assertEqual(sorted(e["arquivo"] for e in boas), ["velho.py", "x/a.py", "x/b.py"])
        self.assertEqual(ruins, [])

    def test_aviso_de_entrada_velha_nomeia_a_lista_dela(self):
        self.escrever(self.antigo, entrada("velho.py", codigo="sumiu()"))
        self.na_pasta("a.py.json", entrada(codigo="sumiu()"))
        avisos = relatorio.aceitar([], self.ler()[0], {"velho.py": [], "a.py": []}, {})
        self.assertEqual(
            avisos,
            [
                "equivalentes.json: não casa com mais nada: velho.py: sumiu()",
                "equivalentes/a.py.json: não casa com mais nada: a.py: sumiu()",
            ],
        )

    def test_as_entradas_do_repositorio_sao_validas_e_sem_repeticao(self):
        boas, ruins = relatorio.ler_equivalentes(RAIZ / aqui.EQUIVALENTES)
        self.assertEqual(ruins, [])
        self.assertTrue(boas)

    def test_nenhuma_lista_da_pasta_fica_vazia(self):
        for lista in (RAIZ / aqui.EQUIVALENTES).with_suffix("").glob("*.json"):
            with self.subTest(lista=lista.name):
                self.assertTrue(json.loads(lista.read_text(encoding="utf-8")))

    def test_as_entradas_do_repositorio_casam_com_o_codigo(self):
        for item in relatorio.ler_equivalentes(RAIZ / aqui.EQUIVALENTES)[0]:
            with self.subTest(arquivo=item["arquivo"], codigo=item["codigo"]):
                linhas = (RAIZ / item["arquivo"]).read_text(encoding="utf-8").split("\n")
                self.assertIn(item["codigo"].strip(), [linha.strip() for linha in linhas])


if __name__ == "__main__":
    unittest.main()
