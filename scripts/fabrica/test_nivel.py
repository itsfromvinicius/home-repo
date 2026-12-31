import io
import runpy
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from scripts.fabrica import nivel
from scripts.fabrica.nivel import AFROUXAMENTO, CONSERTO, Mudanca

ANTES = """import unittest
from scripts.x import f

LIMITE = 1


class Caso(unittest.TestCase):
    def test_um(self):
        self.assertEqual(f(), LIMITE)


if __name__ == "__main__":
    unittest.main()
"""
METODO = "        self.assertEqual(f(), LIMITE)\n"
TESTE = "scripts/fabrica/test_x.py"
RAIZ = Path(__file__).resolve().parents[2]


def mudanca(depois, **campos):
    return Mudanca(**{"nome": TESTE, "estado": "M", "modo": "100644", "antes": ANTES, **campos, "depois": depois})


def no_metodo(extra):
    return ANTES.replace(METODO, METODO + extra)


def no_topo(extra):
    return ANTES.replace("LIMITE = 1\n", "LIMITE = 1\n" + extra)


class SomarTeste(unittest.TestCase):
    def nivel_de(self, depois, **campos):
        return nivel.classificar([mudanca(depois, **campos)])[0]

    def test_metodo_classe_import_constante_e_ajudante_novos_sao_aperto(self):
        casos = {
            "método": no_metodo("\n    def test_dois(self):\n        self.assertTrue(f())\n"),
            "classe": no_topo(
                "\n\nclass Outra(unittest.TestCase):\n    X = 1\n\n    def test_a(self):\n        pass\n"
            ),
            "import": no_topo("import json\nfrom scripts.y import g\n"),
            "constante": no_topo("OUTRA = [1, 2]\n"),
            "ajudante": no_topo("\n\ndef monta():\n    return 1\n"),
        }
        for caso, depois in casos.items():
            with self.subTest(caso):
                self.assertEqual(self.nivel_de(depois), CONSERTO)

    def test_arquivo_de_teste_novo_e_aperto(self):
        self.assertEqual(self.nivel_de(ANTES, antes=None, estado="A"), CONSERTO)

    def test_o_que_enfraquece_ou_deixa_duvida_e_afrouxamento(self):
        casos = {
            "classe antiga renomeada para antes": ANTES.replace("class Caso", "class Aaa"),
            "classe antiga renomeada para depois": ANTES.replace("class Caso", "class Zzz"),
            "import com ponto que troca nome": no_topo("import f.sub\n"),
            "classe de teste apagada": ANTES[: ANTES.index("class Caso")],
            "último bloco apagado": ANTES[: ANTES.index("if __name__")],
            "teste retirado": ANTES.replace("    def test_um(self):\n" + METODO, "    pass\n"),
            "asserção trocada": ANTES.replace("assertEqual(f(), LIMITE)", "assertTrue(True)"),
            "linha somada no teste": ANTES.replace(METODO, "        return\n" + METODO),
            "pulo no teste antigo": ANTES.replace("    def test_um", "    @unittest.skip('x')\n    def test_um"),
            "pulo na classe antiga": ANTES.replace("class Caso", "@unittest.skip('x')\nclass Caso"),
            "teste redefinido": no_metodo("\n    def test_um(self):\n        pass\n"),
            "setUp novo": no_metodo("\n    def setUp(self):\n        pass\n"),
            "classe antiga desligada": no_metodo("\n    __unittest_skip__ = True\n"),
            "código na classe": no_metodo("\n    VALOR = f()\n"),
            "constante trocada": no_topo("LIMITE = 2\n"),
            "constante calculada": no_topo("OUTRA = f()\n"),
            "atributo alheio": no_topo("unittest.TestCase.assertEqual = print\n"),
            "atribuição em atributo": no_topo("f.x = 1\n"),
            "chamada solta": no_topo("f()\n"),
            "import que troca nome": no_topo("from os import getcwd as f\n"),
            "import com estrela": no_topo("from os import *\n"),
            "função que troca nome": no_topo("\n\ndef f():\n    return 1\n"),
            "gancho do unittest": no_topo("\n\ndef load_tests(*a):\n    return None\n"),
            "função decorada": no_topo("\n\n@print\ndef g():\n    pass\n"),
            "classe que troca nome": no_topo("\n\nclass Caso(unittest.TestCase):\n    pass\n"),
            "classe de outra base": no_topo("\n\nclass Outra(f):\n    pass\n"),
            "classe decorada": no_topo("\n\n@print\nclass Outra:\n    pass\n"),
            "classe com metaclasse": no_topo("\n\nclass Outra(metaclass=f):\n    pass\n"),
            "classe com código": no_topo("\n\nclass Outra:\n    f()\n"),
            "sintaxe quebrada": ANTES + "def (:\n",
            "byte nulo": ANTES + "\0",
        }
        for caso, depois in casos.items():
            with self.subTest(caso):
                self.assertEqual(self.nivel_de(depois), AFROUXAMENTO)

    def test_nome_que_so_o_import_antigo_liga_nao_pode_ser_trocado(self):
        antes = no_topo("import os.path\n")
        depois = antes.replace("LIMITE = 1\n", "LIMITE = 1\n\n\ndef os():\n    pass\n")
        self.assertEqual(self.nivel_de(depois, antes=antes), AFROUXAMENTO)

    def test_gancho_ja_citado_no_modulo_continua_vedado(self):
        antes = no_topo("setUpModule = None\n")
        depois = antes.replace("LIMITE = 1\n", "LIMITE = 1\n\n\ndef setUpModule():\n    pass\n")
        self.assertEqual(self.nivel_de(depois, antes=antes), AFROUXAMENTO)

    def test_metodo_somado_em_classe_que_herda_de_outra_base_e_duvida(self):
        antes = ANTES.replace("class Caso(unittest.TestCase)", "class Caso(f)")
        depois = antes.replace(METODO, METODO + "\n    def test_dois(self):\n        pass\n")
        self.assertEqual(self.nivel_de(depois, antes=antes), AFROUXAMENTO)

    def test_apagado_link_ou_ilegivel_e_afrouxamento(self):
        for campos in (
            {"depois": None, "estado": "D", "modo": "000000"},
            {"depois": ANTES, "estado": "T"},
            {"depois": ANTES, "modo": "120000"},
            {"depois": ANTES, "modo": "000000"},
            {"depois": None},
            {"depois": ANTES, "antes": None},
        ):
            with self.subTest(campos=campos):
                self.assertEqual(self.nivel_de(**campos), AFROUXAMENTO)


class Regras(unittest.TestCase):
    def test_plano_classificador_e_travas_sao_sempre_afrouxamento(self):
        for nome in (*nivel.SEMPRE, "scripts/freios/test_graves.py", "scripts/mutar/test_x.py"):
            with self.subTest(nome):
                grau, motivos = nivel.classificar([mudanca(ANTES, antes=None, nome=nome, estado="A")])
                self.assertEqual(grau, AFROUXAMENTO)
                self.assertIn("lista de travas", motivos[0])

    def test_codigo_ou_regra_da_fabrica_e_afrouxamento_mesmo_com_teste_novo(self):
        novo = mudanca(ANTES, antes=None, estado="A")
        for nome in ("scripts/fabrica/passo.py", ".sandcastle/x.ts", "AGENTS.md", "scripts/fabrica/x.test.ts"):
            with self.subTest(nome):
                grau, motivos = nivel.classificar([novo, mudanca(None, nome=nome)])
                self.assertEqual(grau, AFROUXAMENTO)
                self.assertEqual(len(motivos), 1)

    def test_arquivo_fora_da_regra_no_mesmo_diff_tambem_conta(self):
        grau, _ = nivel.classificar([mudanca(ANTES), mudanca(None, nome="scripts/crew_x.py")])
        self.assertEqual(grau, AFROUXAMENTO)

    def test_fora_da_regra_nao_se_aplica(self):
        self.assertEqual(nivel.classificar([mudanca(None, nome="docs/fabrica.md")]), (None, []))
        self.assertIn("não se aplica", nivel.anotacao(None, []))

    def test_diff_vazio_e_afrouxamento(self):
        self.assertEqual(nivel.classificar([])[0], AFROUXAMENTO)

    def test_so_teste_dentro_de_scripts_conta_como_teste(self):
        for nome in (".sandcastle/test_x.py", "scripts/fabrica/x.py", "scripts/fabrica/test_x.json"):
            with self.subTest(nome):
                self.assertFalse(nivel.de_teste(nome))

    def test_nome_de_arquivo_nao_injeta_marcacao(self):
        _, motivos = nivel.classificar([mudanca(None, nome=".claude/<b>\n::error::x")])
        self.assertNotIn("<", motivos[0])
        self.assertNotIn("\n", motivos[0])


class DiffDeVerdade(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name)
        self.git("init", "-q", "-b", "main")
        self.base = self.commit({TESTE: ANTES, "scripts/fabrica/x.py": "A = 1\n"})

    def git(self, *args):
        base = ["git", "-C", str(self.pasta), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.hooksPath=/x"]
        return subprocess.run([*base, *args], capture_output=True, text=True, check=True).stdout.strip()

    def commit(self, arquivos):
        for nome, conteudo in arquivos.items():
            alvo = self.pasta / nome
            alvo.parent.mkdir(parents=True, exist_ok=True)
            alvo.write_bytes(conteudo if isinstance(conteudo, bytes) else conteudo.encode())
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "c")
        return self.git("rev-parse", "HEAD")

    def rodar(self, base, head, *extra):
        saida = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        with redirect_stdout(saida):
            nivel.main([base, head, "--pasta", str(self.pasta), *extra])
        return saida.buffer.getvalue().decode()

    def test_teste_somado_e_anotado_na_tela_e_no_resumo(self):
        head = self.commit({TESTE: no_metodo("\n    def test_dois(self):\n        pass\n")})
        resumo = self.pasta / "resumo.md"
        resumo.write_text("antes\n", encoding="utf-8")
        saida = self.rodar(self.base, head, "--resumo", str(resumo))
        self.assertIn(f"**{CONSERTO}**", saida)
        self.assertIn(f"- {TESTE}: só soma teste", saida)
        self.assertEqual(resumo.read_text(encoding="utf-8"), "antes\n" + saida)

    def test_arquivo_novo_e_apagado_e_movido(self):
        novo = self.commit({"scripts/fabrica/test_y.py": ANTES})
        self.assertIn(f"**{CONSERTO}**", self.rodar(self.base, novo))
        self.git("mv", TESTE, "scripts/fabrica/test_z.py")
        self.git("commit", "-q", "-m", "m")
        self.assertIn("teste apagado, movido", self.rodar(novo, "HEAD"))

    def test_cada_arquivo_do_diff_sai_com_o_seu_nome(self):
        nomes = [f"scripts/fabrica/test_{letra}.py" for letra in "abc"]
        saida = self.rodar(self.base, self.commit(dict.fromkeys(nomes, ANTES)))
        self.assertEqual(
            [linha for linha in saida.splitlines() if linha.startswith("- ")], [f"- {n}: só soma teste" for n in nomes]
        )

    def test_so_roda_quando_e_o_programa_principal(self):
        with patch.object(nivel.sys, "argv", ["nivel"]):
            for nome in ("AAA", "zzz"):
                runpy.run_path(nivel.__file__, run_name=nome)
        comando = [sys.executable, "-m", "scripts.fabrica.nivel", self.base, self.base, "--pasta", str(self.pasta)]
        feito = subprocess.run(comando, cwd=RAIZ, capture_output=True, check=True)
        self.assertIn("diff vazio", feito.stdout.decode("utf-8"))

    def test_compara_com_o_ponto_em_que_o_ramo_saiu(self):
        self.git("checkout", "-q", "-b", "ramo")
        head = self.commit({"scripts/fabrica/test_y.py": ANTES})
        self.git("checkout", "-q", "main")
        andou = self.commit({"scripts/fabrica/x.py": "A = 2\n"})
        self.assertIn(f"**{CONSERTO}**", self.rodar(andou, head))

    def test_teste_que_nao_e_utf8_e_afrouxamento(self):
        head = self.commit({TESTE: b"\xff\n"})
        self.assertIn("não consegui ler o teste", self.rodar(self.base, head))

    def test_diff_que_nao_sai_e_afrouxamento_e_nao_derruba(self):
        saida = self.rodar(self.base, "nao-existe")
        self.assertIn(f"**{AFROUXAMENTO}**", saida)
        self.assertIn("CalledProcessError", saida)

    def test_nao_executa_o_codigo_da_proposta(self):
        marca = self.pasta / "rodou"
        head = self.commit({"scripts/fabrica/test_y.py": f"open({str(marca)!r}, 'w')\n"})
        with patch.object(nivel.sys, "path", [str(self.pasta), *nivel.sys.path]):
            self.assertIn(f"**{AFROUXAMENTO}**", self.rodar(self.base, head))
        self.assertFalse(marca.exists())


class Fluxo(unittest.TestCase):
    def test_roda_o_codigo_da_principal_sem_poder_de_escrever_nem_check_na_pr(self):
        fluxo = (RAIZ / ".github/workflows/nivel-da-regra.yml").read_text(encoding="utf-8")
        self.assertIn("  workflow_run:\n    workflows: [Freios]\n    types: [requested]\n", fluxo)
        self.assertNotIn("pull_request:", fluxo)
        self.assertIn("ref: ${{ github.event.repository.default_branch }}", fluxo)
        self.assertEqual(fluxo.count("uses: "), 1)
        self.assertIn("permissions:\n  contents: read\n", fluxo)
        self.assertNotIn(": write", fluxo)
        self.assertNotIn("secrets.", fluxo)


if __name__ == "__main__":
    unittest.main()
