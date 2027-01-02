import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.fabrica import conserto, observador, prova_de_tela, prova_do_revisor, prova_pedida, ultima_revisao
from scripts.fabrica.entrega import git
from scripts.freios.registro_da_pr import grave

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

RAIZ = Path(__file__).resolve().parents[2]
TESTE = "scripts/tela/conta.test.cjs"
CONTA = "scripts/tela/conta.js"
PELA_SUITE = (
    "import subprocess\nimport unittest\n\n\nclass Roda(unittest.TestCase):\n    def test_roda(self):\n"
    '        subprocess.run(["node", "--test", "conta.test.cjs"], check=True)\n'
)
IGUAL = "module.exports = (n) => n;\n"
DOBRO = "module.exports = (n) => n * 2;\n"


def caso(esperado, opcoes=""):
    return (
        'const assert = require("node:assert/strict");\nconst { describe, test } = require("node:test");\n'
        'const dobrar = require("./conta.js");\n'
        f'describe("conta", () => test("dobro", {opcoes}() => assert.equal(dobrar(3), {esperado})));\n'
    )


class Repositorio(unittest.TestCase):
    def setUp(self):
        pasta = self.enterContext(tempfile.TemporaryDirectory())
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(pasta)
        git("init", "-q", "-b", "main")
        git("config", "user.name", "t")
        git("config", "user.email", "t@example.org")
        git("config", "core.hooksPath", "/dev/null")

    def commit(self, arquivos):
        for nome, texto in arquivos.items():
            Path(nome).parent.mkdir(parents=True, exist_ok=True)
            Path(nome).write_text(texto, encoding="utf-8")
        git("add", *arquivos)
        git("commit", "-qm", "x")
        return git("rev-parse", "HEAD").strip()

    def faltam(self, inicial):
        arquivo = Path(ultima_revisao.NOME).resolve()
        with mock.patch.object(ultima_revisao, "ARQUIVO", arquivo):
            prova_do_revisor.anotar(inicial)
        return ultima_revisao.sem_prova(arquivo.parent, inicial, git("rev-parse", "HEAD").strip())


@unittest.skipUnless(shutil.which("node"), "precisa do node")
class TesteDeNode(Repositorio):
    def setUp(self):
        super().setUp()
        self.inicial = self.commit({CONTA: IGUAL, "scripts/tela/test_conta.py": PELA_SUITE})

    def test_conserto_em_js_com_teste_bom_segue(self):
        self.commit({CONTA: DOBRO, TESTE: caso(6)})
        self.assertEqual([], self.faltam(self.inicial))

    def test_teste_que_ja_passava_pulado_ou_quebrado_e_recusado(self):
        casos = {
            "já passava": (caso(3).replace("3), 3", "0), 0"), ("passou", "passou")),
            "pulado": (caso(6, "{ skip: true }, "), ("erro", "erro")),
            "a fazer": (caso(6, "{ todo: true }, "), ("erro", "erro")),
            "erro que não é asserção": (caso(6).replace("assert.equal", "nada.equal"), ("erro", "erro")),
            "falha com a mudança": (caso(7), ("erro", "erro")),
        }
        for nome, (texto, esperado) in casos.items():
            with self.subTest(nome):
                ponta = self.commit({CONTA: DOBRO, TESTE: texto})
                self.assertEqual(esperado, prova_de_tela.medir(TESTE, self.inicial, ponta))

    def test_erro_sem_a_mudanca_nao_vira_prova_quando_passa_com_ela(self):
        quebrado = self.commit({CONTA: "module.exports = {};\n"})
        ponta = self.commit({CONTA: DOBRO, TESTE: caso(6)})
        self.assertEqual(("erro", "passou"), prova_de_tela.medir(TESTE, quebrado, ponta))
        self.assertEqual([ponta], self.faltam(quebrado))

    def test_mesmo_nome_em_outro_grupo_nao_anula_a_prova(self):
        novo = 'describe("novo", () => test("dobro", () => assert.equal(dobrar.novo(), 1)));\n'
        ponta = self.commit({CONTA: DOBRO + "module.exports.novo = () => 1;\n", TESTE: caso(6) + novo})
        self.assertEqual(("asserção", "passou"), prova_de_tela.medir(TESTE, self.inicial, ponta))

    def test_teste_que_nenhum_teste_python_roda_nao_conta(self):
        solto = "scripts/tela/solto.test.cjs"
        ponta = self.commit({CONTA: DOBRO, solto: caso(6)})
        self.assertEqual(("fora da suíte",) * 2, prova_de_tela.medir(solto, self.inicial, ponta))
        self.assertEqual([ponta], self.faltam(self.inicial))

    def test_so_entra_na_suite_o_que_existe_e_ela_roda(self):
        ponta = self.commit({TESTE: caso(6), "scripts/fora.test.ts": "", "web/conta.test.cjs": ""})
        for nome in ("scripts/fora.test.ts", "web/conta.test.cjs", "scripts/tela/sumiu.test.cjs"):
            with self.subTest(nome):
                self.assertFalse(prova_de_tela.roda_na_suite(ponta, nome))
        self.assertTrue(prova_de_tela.roda_na_suite(ponta, TESTE))

    def test_mesmo_nome_em_pasta_que_ninguem_roda_nao_conta(self):
        outro, dentro = "scripts/outro/conta.test.cjs", "scripts/tela/partes/conta.test.cjs"
        ponta = self.commit({outro: caso(6), dentro: caso(6), "scripts/tela/ta.test.cjs": caso(6)})
        for nome in (outro, dentro, "scripts/tela/ta.test.cjs"):
            with self.subTest(nome):
                self.assertFalse(prova_de_tela.roda_na_suite(ponta, nome))
        for citado in ('"partes/conta.test.cjs"', 'PASTA.with_name("partes") / "conta.test.cjs"'):
            with self.subTest(citado):
                ponta = self.commit({"scripts/tela/test_partes.py": f'["node", "--test", {citado}]\n'})
                self.assertTrue(prova_de_tela.roda_na_suite(ponta, dentro))

    def test_pr_com_python_e_js_cobra_cada_commit(self):
        self.commit({CONTA: DOBRO, TESTE: caso(6)})
        sem = self.commit({"scripts/soma.py": "def mais(n):\n    return n\n"})
        self.assertEqual([sem], self.faltam(self.inicial))
        python = (
            "import unittest\n\nfrom scripts.soma import mais\n\n\nclass Soma(unittest.TestCase):\n"
            "    def test_mais(self):\n        self.assertEqual(4, mais(3))\n"
        )
        provado = self.commit({"scripts/soma.py": "def mais(n):\n    return n + 1\n", "scripts/test_soma.py": python})
        self.assertNotIn(provado, self.faltam(self.inicial))

    def test_pedido_de_prova_mede_o_caminho_citado(self):
        git("update-ref", "refs/remotes/origin/main", self.inicial)
        ponta = self.commit({CONTA: DOBRO, TESTE: caso(6)})
        provas = conserto.medir_provas(f"- Prova: Teste: {TESTE}\n", ponta)
        self.assertEqual(("asserção", "passou"), (provas[TESTE]["antes"], provas[TESTE]["depois"]))
        self.assertIn("6", provas[TESTE]["saida"])
        self.assertIsNone(prova_pedida.reprovada(provas))
        self.assertIn(f"Comando: node --test {TESTE} |", prova_pedida.linhas_da_prova(provas))

    def test_achado_perigoso_fecha_com_teste_de_tela_medido(self):
        ponta = self.commit({CONTA: DOBRO, TESTE: caso(6)})
        linha = f"- Achado 1: fechado | Commit: {ponta} | Teste: {TESTE}\n"
        self.assertEqual([TESTE], conserto.testes_citados(conserto.ler_resposta(linha)))
        self.assertTrue(conserto.falhava_e_passa(TESTE, self.inicial, ponta))
        self.assertFalse(conserto.falhava_e_passa(TESTE, ponta, ponta))

    def test_pedido_de_prova_aceita_so_teste_que_a_suite_roda(self):
        ponta = self.commit({TESTE: caso(6), "scripts/tela/solto.test.cjs": "", CONTA: DOBRO})
        self.assertTrue(conserto.de_teste_da_suite(ponta, TESTE))
        self.assertTrue(conserto.de_teste_da_suite(ponta, "scripts/tela/test_conta.py"))
        for nome in (CONTA, "scripts/tela/solto.test.cjs"):
            self.assertFalse(conserto.de_teste_da_suite(ponta, nome))


class Leitura(unittest.TestCase):
    def test_de_tela_reconhece_so_o_teste_de_tela(self):
        for nome in ("scripts/a.test.cjs", "scripts/a.test.mjs", ".sandcastle/a.test.ts"):
            self.assertTrue(ultima_revisao.de_tela(nome), nome)
        for nome in ("scripts/a.js", "scripts/test_a.py", "docs/a.md"):
            self.assertFalse(ultima_revisao.de_tela(nome), nome)

    def test_so_o_caminho_de_teste_de_tela_e_citavel(self):
        nomes = [TESTE, ".sandcastle/agent-workflows/review/x-y.test.ts", "scripts/a/b.test.mjs"]
        linhas = "".join(f"- Prova: Teste: {nome}\n" for nome in nomes)
        self.assertEqual(nomes, prova_pedida.citados(linhas))
        for nome in ("scripts/../x.test.cjs", "/tmp/x.test.cjs", "scripts/x.js", "web/x.test.cjs"):
            with self.subTest(nome):
                self.assertEqual([], prova_pedida.citados(f"- Prova: Teste: {nome}\n"))

    def test_fora_da_suite_diz_o_motivo_e_o_comando_muda_por_linguagem(self):
        medida = {"antes": "fora da suíte", "depois": "fora da suíte"}
        self.assertEqual(f"o teste {TESTE} não roda na suíte", prova_pedida.motivo_do_teste(TESTE, medida))
        vitest = ".sandcastle/agent-workflows/x.test.ts"
        self.assertEqual(f"vitest run {vitest}", prova_pedida.comando_da_prova(vitest))
        self.assertEqual("python3 -m unittest scripts.a", prova_pedida.comando_da_prova("scripts.a"))

    def test_mudar_a_medicao_de_tela_pede_prova_e_o_sim_do_dono(self):
        for nome in (
            "scripts/fabrica/prova_de_tela.py",
            "scripts/fabrica/medir.sh",
        ):
            self.assertTrue(grave([nome]))

    def test_o_teste_isolado_acha_o_navegador_instalado(self):
        with mock.patch.dict(os.environ, {"PLAYWRIGHT_BROWSERS_PATH": "/x"}):
            self.assertEqual("/x", observador.navegadores())
        with mock.patch.dict(os.environ, {"HOME": "/h", "PLAYWRIGHT_BROWSERS_PATH": ""}):
            self.assertEqual("/h/.cache/ms-playwright", observador.navegadores())


class NavegadorNoIsolamento(Repositorio):
    def test_quem_procura_o_navegador_na_pasta_de_casa_acha(self):
        procura = (
            "import unittest\nfrom pathlib import Path\n\n\nclass Casa(unittest.TestCase):\n    def test_casa(self):\n"
            '        self.assertTrue(Path("~/.cache/ms-playwright/chromium-1").expanduser().is_dir())\n'
        )
        ponta = self.commit({"scripts/test_casa.py": procura})
        instalados = Path("instalados").resolve()
        (instalados / "chromium-1").mkdir(parents=True)
        with mock.patch.dict(os.environ, {"PLAYWRIGHT_BROWSERS_PATH": str(instalados)}):
            visto = observador.executar(ponta, "", observador.Alvo("scripts.test_casa.Casa.test_casa", ponta))[1]
        self.assertEqual("passou", visto)
        self.assertTrue((instalados / "chromium-1").is_dir())


@unittest.skipUnless((RAIZ / ".sandcastle/node_modules/.bin/vitest").exists(), "precisa do vitest")
class TesteDoVitest(Repositorio):
    def test_conserto_em_ts_com_teste_bom_segue(self):
        self.enterContext(mock.patch.dict(os.environ, {"GITHUB_WORKSPACE": str(RAIZ)}))
        fonte, teste = ".sandcastle/agent-workflows/conta.ts", ".sandcastle/agent-workflows/conta.test.ts"
        inicial = self.commit({fonte: "export const dobrar = (n: number) => n;\n"})
        texto = (
            'import { expect, it } from "vitest";\nimport { dobrar } from "./conta";\n'
            'it("dobra", () => expect(dobrar(3)).toBe(6));\nit.skip("fora", () => {});\n'
        )
        ponta = self.commit({fonte: "export const dobrar = (n: number) => n * 2;\n", teste: texto})
        self.assertEqual(("asserção", "passou"), prova_de_tela.medir(teste, inicial, ponta))
        self.assertEqual(("passou", "passou"), prova_de_tela.medir(teste, ponta, ponta))


class ReciboDoVitest(unittest.TestCase):
    def test_pulado_nao_conta_e_erro_nao_e_assercao(self):
        casos = [
            {"fullName": "a", "status": "passed", "failureMessages": []},
            {"fullName": "b", "status": "failed", "failureMessages": ["AssertionError: x"]},
            {"fullName": "c", "status": "failed", "failureMessages": ["TypeError: x"]},
            {"fullName": "d", "status": "failed", "failureMessages": []},
            {"fullName": "e", "status": "skipped", "failureMessages": []},
        ]
        with tempfile.TemporaryDirectory() as pasta:
            recibo = Path(pasta, "r.json")
            recibo.write_text(json.dumps({"testResults": [{"assertionResults": casos}]}), encoding="utf-8")
            lidos = prova_de_tela.casos_do_vitest(recibo)
        self.assertEqual([("a", "passou"), ("b", "asserção"), ("c", "erro"), ("d", "erro")], lidos)

    def test_saida_ruim_nao_prova(self):
        antes = [("a", "asserção")]
        self.assertEqual(("asserção", "passou"), prova_de_tela.comparar(antes, [("a", "passou")], 0))
        self.assertEqual(("erro", "erro"), prova_de_tela.comparar(antes, [("a", "passou")], 1))

    def test_nome_repetido_prova_so_quando_todos_os_iguais_rodam_e_passam(self):
        passou, falhou, quebrou = ("a", "passou"), ("a", "asserção"), ("a", "erro")
        self.assertEqual(("asserção", "passou"), prova_de_tela.comparar([passou, falhou], [passou, passou], 0))
        self.assertEqual(("passou", "passou"), prova_de_tela.comparar([passou, passou], [passou, passou], 0))
        for antes, depois in (([passou, falhou], [passou]), ([quebrou, falhou], [passou, passou])):
            with self.subTest(antes=antes, depois=depois):
                self.assertEqual(("erro", "passou"), prova_de_tela.comparar(antes, depois, 0))


PAGINA = '<style>p {{ width: {}px; }}</style><p id="p">x</p>\n'
NAVEGADOR = """import unittest
from pathlib import Path

from playwright.sync_api import sync_playwright


class Largura(unittest.TestCase):
    def test_largura(self):
        with sync_playwright() as pw:
            navegador = pw.webkit.launch()
            pagina = navegador.new_page()
            pagina.set_content(Path("scripts/tela/p.html").read_text())
            largura = pagina.eval_on_selector("#p", "e => e.getBoundingClientRect().width")
            navegador.close()
        self.assertEqual(40, largura)
"""


@unittest.skipUnless(sync_playwright, "playwright não instalado: roda no CI")
class SoCss(Repositorio):
    def test_antes_e_depois_medido_no_navegador(self):
        inicial = self.commit({"scripts/tela/p.html": PAGINA.format(90)})
        self.commit({"scripts/tela/p.html": PAGINA.format(40), "scripts/test_largura.py": NAVEGADOR})
        self.assertEqual([], self.faltam(inicial))


if __name__ == "__main__":
    unittest.main()
