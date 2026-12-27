import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.freios import fronteiras, fronteiras_js, fronteiras_mapa, fronteiras_python, principal
from scripts.freios.fronteiras_mapa import LISTA
from scripts.freios.git import montar_contexto

CALMO = {".pi/x/calmo": [".pi/x/calmo", ".pi/x/lib/calmo"]}
VAZIA = {
    "prefixos": {"scripts/crew": "crew"},
    "prefixos_js": CALMO,
    "entradas": {},
    "conhecidas": {"entrada": [], "ciclo": []},
}
LOJA = {
    "scripts/__init__.py": "",
    "scripts/loja/__init__.py": "",
    "scripts/loja/venda.py": "from scripts.loja import estoque\n",
    "scripts/loja/estoque.py": "TOTAL = 1\n",
    "scripts/caixa/__init__.py": "",
    "scripts/caixa/conta.py": "from scripts.loja import venda\n",
    "web/a/entrada.ts": "export { um } from './dentro.ts';\n",
    "web/a/dentro.ts": "export const um = 1;\n",
    "web/b/uso.ts": "import { um } from '../a/entrada.ts';\nexport const dois = um + 1;\n",
}
QUEM = ("-c", "user.name=a", "-c", "user.email=a@b.c")
ENTRADAS = {"scripts/loja": ["venda"], "web/a": ["entrada.ts"], ".pi/x/calmo": ["calmo.ts"]}


class ComRepositorio(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.raiz = Path(pasta.name)
        self.git("init", "-q")
        self.a_caminho = {"entrada": [], "ciclo": []}
        self.da_main = {**VAZIA, "entradas": ENTRADAS}
        self.guardar({**LOJA, LISTA: json.dumps(self.da_main)})
        self.git(*QUEM, "commit", "-q", "--no-verify", "-m", "base")

    def git(self, *args):
        ambiente = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        subprocess.run(["git", *args], cwd=self.raiz, env=ambiente, check=True, capture_output=True)

    def escrever(self, arquivos):
        for nome, texto in arquivos.items():
            destino = self.raiz / nome
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_text(texto, encoding="utf-8")

    def guardar(self, arquivos):
        self.escrever(arquivos)
        self.git("add", "--", *arquivos)

    def conferir(self, modo="tudo", base=None):
        listas = {"fronteiras.json": self.da_main, fronteiras_mapa.A_CAMINHO: self.a_caminho}
        with mock.patch.object(fronteiras_mapa, "carregar_json", side_effect=listas.get):
            self.ctx = montar_contexto(self.raiz, modo, base)
            return fronteiras.verificar(self.ctx)


class TesteDePython(ComRepositorio):
    def test_pela_entrada_passa(self):
        self.assertEqual(self.conferir(), [])
        self.assertEqual(self.ctx.avisos, [])

    def test_import_que_ja_vinha_numa_pr_aberta_passa_e_outro_nao(self):
        self.a_caminho["entrada"] = ["scripts.caixa.conta -> scripts.loja.estoque"]
        self.assertEqual(self.conferir(), [])
        self.guardar(
            {
                "scripts/caixa/conta.py": "from scripts.loja import estoque\n",
                "scripts/caixa/nova.py": "from scripts.loja import estoque\n",
            }
        )
        [achado] = self.conferir()
        self.assertEqual(achado.arquivo, "scripts/caixa/nova.py")

    def test_pasta_sem_init_tambem_e_modulo(self):
        self.guardar(
            {
                "scripts/solta/peca.py": "TOTAL = 1\n",
                "scripts/caixa/conta.py": "from scripts.solta import peca\n",
            }
        )
        for modo in ("tudo", "commit"):
            [achado] = self.conferir(modo)
            self.assertIn("scripts.solta.peca", achado.detalhe)

    def test_por_dentro_reprova_e_diz_a_entrada(self):
        self.guardar({"scripts/caixa/conta.py": "from scripts.loja import estoque\n"})
        [achado] = self.conferir("commit")
        self.assertEqual((achado.arquivo, achado.linha), ("scripts/caixa/conta.py", 1))
        self.assertIn("entre por scripts.loja.venda", achado.detalhe)

    def test_teste_de_outro_modulo_tambem_entra_pela_entrada(self):
        self.guardar({"scripts/caixa/test_conta.py": "from scripts.loja.estoque import TOTAL\n"})
        [achado] = self.conferir("commit")
        self.assertEqual(achado.arquivo, "scripts/caixa/test_conta.py")

    def test_teste_do_proprio_modulo_e_livre(self):
        self.guardar({"scripts/loja/test_estoque.py": "from scripts.loja.estoque import TOTAL\n"})
        self.assertEqual(self.conferir("commit"), [])

    def test_modulo_novo_nasce_fechado(self):
        self.guardar(
            {
                "scripts/nova/__init__.py": "",
                "scripts/nova/peca.py": "",
                "scripts/caixa/conta.py": "from scripts.nova import peca\n",
            }
        )
        [achado] = self.conferir("commit")
        self.assertIn("esse módulo ainda não tem entrada", achado.detalhe)

    def test_arquivos_crew_formam_um_modulo(self):
        self.guardar(
            {
                "scripts/crew.py": "from scripts import crew_fila\n",
                "scripts/crew_fila.py": "",
                "scripts/caixa/conta.py": "from scripts import crew_fila\n",
            }
        )
        [achado] = self.conferir("commit")
        self.assertIn("de dentro de scripts/crew", achado.detalhe)
        self.assertEqual(achado.arquivo, "scripts/caixa/conta.py")

    def test_a_branch_nao_abre_o_crew_tirando_o_prefixo(self):
        self.guardar(
            {
                LISTA: json.dumps({**self.da_main, "prefixos": {}}),
                "scripts/crew_fila.py": "",
                "scripts/caixa/conta.py": "from scripts import crew_fila\n",
            }
        )
        self.assertEqual(len(self.conferir()), 1)

    def test_ciclo_entre_modulos_reprova(self):
        self.guardar({"scripts/loja/venda.py": "from scripts.caixa import conta\n"})
        self.assertTrue(any(a.detalhe.startswith("ciclo: ") for a in self.conferir()))

    def test_ciclo_dentro_do_modulo_reprova(self):
        self.guardar({"scripts/loja/estoque.py": "from scripts.loja import venda\n"})
        self.assertTrue(any(a.detalhe.startswith("ciclo: ") for a in self.conferir()))

    def test_conhecida_passa_e_outra_no_mesmo_arquivo_reprova(self):
        linha = "scripts.caixa.conta -> scripts.loja.estoque"
        self.da_main = {**self.da_main, "conhecidas": {"entrada": [linha], "ciclo": []}}
        self.guardar(
            {
                LISTA: json.dumps(self.da_main),
                "scripts/loja/preco.py": "",
                "scripts/caixa/conta.py": "from scripts.loja import estoque\n",
            }
        )
        self.assertEqual(self.conferir("commit"), [])
        self.guardar({"scripts/caixa/conta.py": "from scripts.loja import estoque, preco\n"})
        [achado] = self.conferir("commit")
        self.assertIn("scripts.loja.preco", achado.detalhe)

    def test_a_branch_nao_se_perdoa_sozinha(self):
        proposta = {
            **self.da_main,
            "conhecidas": {"entrada": ["scripts.caixa.conta -> scripts.loja.estoque"], "ciclo": []},
        }
        self.guardar({LISTA: json.dumps(proposta), "scripts/caixa/conta.py": "from scripts.loja import estoque\n"})
        self.assertEqual(len(self.conferir()), 1)

    def test_conhecida_que_sumiu_tem_de_sair_da_lista(self):
        for grupo in ("entrada", "ciclo"):
            with self.subTest(grupo):
                conhecidas = {"entrada": [], "ciclo": [], grupo: ["scripts.caixa.conta -> scripts.loja.estoque"]}
                self.da_main = {**self.da_main, "conhecidas": conhecidas}
                self.guardar({LISTA: json.dumps(self.da_main)})
                [achado] = self.conferir()
                self.assertEqual(achado.arquivo, LISTA)
                self.guardar({LISTA: json.dumps({**self.da_main, "conhecidas": VAZIA["conhecidas"]})})
                self.assertEqual(self.conferir(), [])

    def test_vale_o_stage_e_nao_o_disco(self):
        ruim, bom = "from scripts.loja import estoque\n", LOJA["scripts/caixa/conta.py"]
        self.guardar({"scripts/caixa/conta.py": ruim})
        self.escrever({"scripts/caixa/conta.py": bom})
        self.assertEqual(len(self.conferir("commit")), 1)
        self.guardar({"scripts/caixa/conta.py": f"{bom}\n"})
        self.escrever({"scripts/caixa/conta.py": ruim, "scripts/caixa/solto.py": ruim})
        self.assertEqual(self.conferir("commit"), [])

    def test_python_quebrado_nao_passa_calado(self):
        self.guardar({"scripts/caixa/conta.py": "def (\n"})
        [achado] = self.conferir("commit")
        self.assertIn("não terminou", achado.detalhe)


class NoCommitSoOsImportsDoStage(ComRepositorio):
    def test_nao_chama_as_ferramentas_e_diz_que_nao_ve_ciclo(self):
        self.guardar(
            {
                "scripts/caixa/conta.py": "from scripts.loja import estoque\n",
                "web/b/uso.ts": LOJA["web/b/uso.ts"] + "\n",
            }
        )
        with (
            mock.patch.object(fronteiras_python, "rodar", side_effect=AssertionError("import-linter no commit")),
            mock.patch.object(fronteiras_js, "rodar", side_effect=AssertionError("dependency-cruiser no commit")),
        ):
            [achado] = self.conferir("commit")
        self.assertEqual((achado.arquivo, achado.linha), ("scripts/caixa/conta.py", 1))
        self.assertIn("ciclos ficam para o CI", " ".join(self.ctx.avisos))

    def test_ciclo_so_o_ci_ve(self):
        self.guardar({"scripts/loja/estoque.py": "from scripts.loja import venda\n"})
        self.assertEqual(self.conferir("commit"), [])
        self.assertTrue(any(a.detalhe.startswith("ciclo: ") for a in self.conferir()))

    def test_formas_de_import_do_python(self):
        for texto in (
            "import scripts.loja.estoque\n",
            "from scripts.loja.estoque import TOTAL\n",
            "from ..loja import estoque\n",
            "from ..loja.estoque import TOTAL as t\n",
            "def f():\n    from scripts.loja import venda, estoque\n",
        ):
            with self.subTest(texto):
                self.guardar({"scripts/caixa/conta.py": texto})
                [achado] = self.conferir("commit")
                self.assertIn("scripts.loja.estoque", achado.detalhe)

    def test_formas_de_import_do_js(self):
        for texto in (
            "import { um } from '../a/dentro.ts';\n",
            'import type { U } from "../a/dentro";\n',
            "import '../a/dentro.js';\n",
            "export * from '../a/dentro.ts';\n",
            "export {\n  um, // o primeiro\n} from '../a/dentro.ts';\n",
            "const d = require('../a/dentro.ts');\n",
            "const d = await import('../a/dentro.ts');\n",
            "const s = `${require('../a/dentro.ts')}`;\n",
        ):
            with self.subTest(texto):
                self.guardar({"web/b/uso.ts": texto})
                [achado] = self.conferir("commit")
                self.assertIn("web/a/dentro.ts", achado.detalhe)

    def test_import_dentro_de_texto_ou_comentario_nao_conta(self):
        texto = (
            "// import x from '../a/dentro.ts'\n/* require('../a/dentro.ts') */\n"
            "const a = \"import x from '../a/dentro.ts'\";\nconst b = `require('../a/dentro.ts') ${1}`;\n"
            "const c = /require('..\\/a\\/dentro.ts')/;\nobj.require('../a/dentro.ts');\n"
        )
        self.guardar({"web/b/uso.ts": texto})
        self.assertEqual(self.conferir("commit"), [])

    def test_js_vale_o_stage_e_nao_o_disco(self):
        ruim, bom = "import '../a/dentro.ts';\n", LOJA["web/b/uso.ts"]
        self.guardar({"web/b/uso.ts": ruim})
        self.escrever({"web/b/uso.ts": bom})
        self.assertEqual(len(self.conferir("commit")), 1)
        self.guardar({"web/b/uso.ts": bom + "\n"})
        self.escrever({"web/b/uso.ts": ruim})
        self.assertEqual(self.conferir("commit"), [])


class TesteDeJs(ComRepositorio):
    def test_por_dentro_reprova_e_diz_a_entrada(self):
        self.guardar({"web/b/uso.ts": "import { um } from '../a/dentro.ts';\nexport const dois = um;\n"})
        [achado] = self.conferir("commit")
        self.assertEqual(achado.arquivo, "web/b/uso.ts")
        self.assertIn("entre por web/a/entrada.ts", achado.detalhe)

    def test_arquivo_novo_na_pasta_de_cima_nao_junta_as_de_baixo(self):
        self.guardar({"web/x.ts": "export const x = 1;\n", "web/b/uso.ts": "export { um } from '../a/dentro.ts';\n"})
        [achado] = self.conferir()
        self.assertIn("entre por web/a/entrada.ts", achado.detalhe)

    def test_prefixo_novo_na_branch_nao_vale(self):
        proposta = {
            **self.da_main,
            "prefixos_js": {**CALMO, "web/tudo": ["web/"]},
            "prefixos": {"scripts/loja": "solto"},
        }
        self.guardar(
            {
                LISTA: json.dumps(proposta),
                "web/b/uso.ts": "export { um } from '../a/dentro.ts';\n",
                "scripts/solto.py": "from scripts.loja import estoque\n",
            }
        )
        self.assertEqual(len(self.conferir()), 2)

    def test_arquivos_de_mesmo_prefixo_formam_um_modulo(self):
        self.guardar(
            {
                ".pi/x/calmo.ts": "export { a } from './lib/calmo-peca.ts';\n",
                ".pi/x/lib/calmo-peca.ts": "export const a = 1;\n",
                ".pi/x/outro.ts": "export { a } from './calmo.ts';\n",
            }
        )
        self.assertEqual(self.conferir("commit"), [])
        self.guardar({".pi/x/outro.ts": "export { a } from './lib/calmo-peca.ts';\n"})
        [achado] = self.conferir("commit")
        self.assertIn("entre por .pi/x/calmo.ts", achado.detalhe)

    def test_ciclo_reprova(self):
        self.guardar(
            {"web/a/dentro.ts": "import * as e from './entrada.ts';\nexport const um = 1;\nexport const z = e;\n"}
        )
        self.assertTrue(any(a.detalhe.startswith("ciclo com ") for a in self.conferir()))

    def test_vale_o_stage_e_nao_o_disco(self):
        ruim = "import { um } from '../a/dentro.ts';\nexport const dois = um;\n"
        self.guardar({"web/b/uso.ts": ruim})
        self.escrever({"web/b/uso.ts": LOJA["web/b/uso.ts"]})
        self.assertEqual(len(self.conferir("commit")), 1)

    def test_saida_sem_arquivo_lido_nao_passa(self):
        resposta = mock.Mock(stdout='{"summary": {"totalCruised": 0, "violations": []}}', stderr="")
        self.guardar({"web/b/uso.ts": "export const x = 1;\n"})
        with mock.patch.object(fronteiras_js, "rodar", return_value=resposta):
            self.assertEqual(len(self.conferir()), 1)


class TesteDoCommit(ComRepositorio):
    def ferramentas_que_rodam(self, arquivo):
        self.git("reset", "-q", "--hard")
        self.guardar({arquivo: json.dumps(self.da_main, indent=1) if arquivo == LISTA else "Y = 2\n"})
        parada = subprocess.CompletedProcess([], 1, "", "")
        python = mock.patch.object(fronteiras_python, "rodar", return_value=({}, parada))
        js = mock.patch.object(fronteiras_js, "rodar", return_value=parada)
        with python as rodou_python, js as rodou_js:
            self.conferir("commit")
        return rodou_python.called, rodou_js.called

    def test_no_commit_nenhuma_ferramenta_roda(self):
        for arquivo in ("leia.md", "scripts/loja/estoque.py", "web/a/dentro.ts", LISTA):
            with self.subTest(arquivo):
                self.assertEqual(self.ferramentas_que_rodam(arquivo), (False, False))

    def test_sem_a_ferramenta_avisa_e_o_ci_reprova_o_pulo(self):
        with mock.patch.object(fronteiras_python, "executavel", return_value=None):
            self.assertEqual(self.conferir(), [])
        self.assertIn("pulado", self.ctx.avisos[0])
        self.assertIn(fronteiras.ID, self.ctx.sem_conferir)

    def test_roda_no_commit_e_no_ci(self):
        self.assertIn(fronteiras, principal.NO_COMMIT)
        self.assertIn(fronteiras, principal.DO_REPOSITORIO)

    def test_apagar_a_lista_reprova(self):
        self.git("rm", "-q", LISTA)
        [achado] = self.conferir(base="HEAD")
        self.assertIn("traga de volta", achado.detalhe)

    def test_ramo_que_saiu_antes_da_lista_so_recebe_aviso(self):
        self.git("checkout", "-q", "--orphan", "antiga")
        self.git("rm", "-q", "--cached", LISTA)
        self.git(*QUEM, "commit", "-q", "--no-verify", "-m", "antes da lista")
        self.git("branch", "com-lista")
        self.git("symbolic-ref", "HEAD", "refs/heads/com-lista")
        self.git("add", LISTA)
        self.git(*QUEM, "commit", "-q", "--no-verify", "-m", "lista")
        self.git("symbolic-ref", "HEAD", "refs/heads/antiga")
        self.git("rm", "-q", "--cached", LISTA)
        self.assertEqual(self.conferir(base="com-lista"), [])
        [aviso] = self.ctx.avisos
        self.assertIn("nada é cobrado até trazer a base", aviso)
        self.assertNotIn("pulado", aviso)

    def test_repositorio_sem_a_lista_nao_e_cobrado(self):
        self.git("rm", "-q", LISTA)
        self.guardar({"scripts/caixa/conta.py": "from scripts.loja import estoque\n"})
        self.assertEqual(self.conferir(), [])


if __name__ == "__main__":
    unittest.main()
