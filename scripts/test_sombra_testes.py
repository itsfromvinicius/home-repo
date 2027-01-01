import contextlib
import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts import sombra_testes

BASE = {
    "scripts/__init__.py": "",
    "scripts/folha.py": "VALOR = 1\n",
    "scripts/meio.py": "from scripts import folha\n",
    "scripts/outro.py": "VALOR = 2\n",
    "scripts/pacote/__init__.py": "from scripts.pacote import dentro\n",
    "scripts/pacote/dentro.py": "",
    "scripts/pacote/vizinho.py": "",
    "scripts/pacote/relativo.py": "from . import vizinho\n",
    "scripts/test_meio.py": "from scripts import meio\n",
    "scripts/test_outro.py": "import scripts.outro\n",
    "scripts/test_vizinho.py": "from scripts.pacote import vizinho\n",
    "scripts/test_relativo.py": "from scripts.pacote.relativo import vizinho\n",
    "config.json": "{}\n",
}


class Repositorio(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.raiz = Path(pasta.name)
        self.git("init", "-q")
        self.base = self.commit(BASE)

    def git(self, *args):
        comando = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "core.hooksPath=/dev/null"]
        return subprocess.run([*comando, *args], cwd=self.raiz, check=True, capture_output=True, text=True).stdout

    def commit(self, arquivos):
        for caminho, texto in arquivos.items():
            destino = self.raiz / caminho
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_text(texto, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-qm", "c", "--allow-empty")
        return self.git("rev-parse", "HEAD").strip()

    def calcular(self, arquivos, falhas=()):
        return sombra_testes.calcular(self.raiz, self.base, self.commit(arquivos), falhas)

    def assert_completa(self, resultado, motivo):
        self.assertTrue(resultado.completa)
        self.assertIn(motivo, " ".join(resultado.motivos))
        self.assertIn("scripts/test_outro.py", resultado.testes)


class Selecao(Repositorio):
    def test_falha_plantada_fora_da_selecao_e_escape(self):
        falhas = ["scripts.test_meio.T.test_a", "test_b (scripts.test_outro.T.test_b)"]
        resultado = self.calcular({"scripts/folha.py": "VALOR = 3\n"}, falhas)
        self.assertFalse(resultado.completa)
        self.assertEqual(resultado.testes, ["scripts/test_meio.py"])
        self.assertEqual(resultado.escapes, ["test_b (scripts.test_outro.T.test_b)"])

    def test_importacao_indireta_pelo_init_do_pacote(self):
        resultado = self.calcular({"scripts/pacote/dentro.py": "VALOR = 1\n"})
        self.assertEqual(resultado.testes, ["scripts/test_relativo.py", "scripts/test_vizinho.py"])

    def test_importacao_relativa(self):
        resultado = self.calcular({"scripts/pacote/vizinho.py": "VALOR = 1\n"})
        self.assertEqual(resultado.testes, ["scripts/test_relativo.py", "scripts/test_vizinho.py"])

    def test_alvo_citado_em_texto(self):
        self.base = self.commit(
            {
                "scripts/test_comando.py": 'COMANDO = ["python", "-m", "scripts.folha"]\n',
                "scripts/test_caminho.py": 'COMANDO = "python scripts/folha.py"\n',
                "scripts/test_remendo.py": 'ALVO = "scripts.folha.VALOR"\n',
            }
        )
        resultado = self.calcular({"scripts/folha.py": "VALOR = 3\n"})
        self.assertEqual(
            resultado.testes,
            ["scripts/test_caminho.py", "scripts/test_comando.py", "scripts/test_meio.py", "scripts/test_remendo.py"],
        )

    def test_caminho_em_pasta_com_ponto(self):
        self.base = self.commit(
            {
                ".ferramentas/alvo.py": "",
                "scripts/test_oculto.py": 'ALVO = "./.ferramentas/alvo.py"\n',
                "scripts/test_acima.py": 'ALVO = "../.ferramentas/alvo.py"\n',
            }
        )
        resultado = self.calcular({".ferramentas/alvo.py": "VALOR = 1\n"})
        self.assertEqual(resultado.testes, ["scripts/test_acima.py", "scripts/test_oculto.py"])

    def test_importacao_relativa_de_dois_niveis(self):
        self.base = self.commit(
            {
                "scripts/pacote/sub/acima.py": "from .. import vizinho\n",
                "scripts/test_acima.py": "from scripts.pacote.sub import acima\n",
            }
        )
        resultado = self.calcular({"scripts/pacote/vizinho.py": "VALOR = 1\n"})
        self.assertIn("scripts/test_acima.py", resultado.testes)

    def test_inicializacao_de_cada_pacote_pai_conta(self):
        self.base = self.commit(
            {
                "scripts/alto.py": "",
                "scripts/baixo.py": "",
                "scripts/a/__init__.py": "from scripts import alto\n",
                "scripts/a/b/__init__.py": "from scripts import baixo\n",
                "scripts/a/b/c.py": "",
                "scripts/test_fundo.py": "import scripts.a.b.c\n",
                "scripts/test_pai.py": "import scripts.a\n",
            }
        )
        alto = self.calcular({"scripts/alto.py": "VALOR = 1\n"})
        self.assertEqual(alto.testes, ["scripts/test_fundo.py", "scripts/test_pai.py"])
        self.base = self.git("rev-parse", "HEAD").strip()
        baixo = self.calcular({"scripts/baixo.py": "VALOR = 1\n"})
        self.assertEqual(baixo.testes, ["scripts/test_fundo.py"])

    def test_fonte_sem_quebra_de_linha_no_fim(self):
        self.base = self.commit(
            {"scripts/test_curto.py": "from scripts import folha", "scripts/test_z.py": "import scripts.folha"}
        )
        resultado = self.calcular({"scripts/folha.py": "VALOR = 3\n"})
        self.assertEqual(resultado.testes, ["scripts/test_curto.py", "scripts/test_meio.py", "scripts/test_z.py"])

    def test_quais_cargas_entram_sempre(self):
        cargas = {
            "test_sem_argumento": "import_module()",
            "test_relativa": 'import_module(".x", P)',
            "test_por_variavel": 'spec_from_file_location("n", CAMINHO)',
            "test_nome_fixo": 'import_module("json")',
            "test_caminho_fixo": 'spec_from_file_location(NOME, "nada.txt")',
            "test_funcao_comum": "carregar(NOME)",
            "test_embutida": '__import__(NOME, "json")',
            "test_roda_caminho": 'run_path(CAMINHO, "json")',
            "test_roda_modulo": 'run_module("json", NOME)',
        }
        self.base = self.commit({f"scripts/{nome}.py": f"{texto}\n" for nome, texto in cargas.items()})
        resultado = self.calcular({"scripts/outro.py": "VALOR = 3\n"})
        esperados = ["embutida", "outro", "por_variavel", "relativa", "roda_caminho", "sem_argumento"]
        self.assertEqual(resultado.testes, [f"scripts/test_{nome}.py" for nome in esperados])

    def test_modulo_com_carga_dinamica_que_mudou(self):
        self.base = self.commit(
            {"scripts/carga.py": "import_module(NOME)\n", "scripts/test_carga.py": "from scripts import carga\n"}
        )
        resultado = self.calcular({"scripts/carga.py": "import_module(OUTRO)\n"})
        self.assertEqual(resultado.testes, ["scripts/test_carga.py"])

    def test_carga_dinamica_sem_nome_fixo_entra_sempre(self):
        texto = "import importlib\nimportlib.import_module(NOME)\n"
        self.base = self.commit({"scripts/test_dinamico.py": texto})
        resultado = self.calcular({"scripts/folha.py": "VALOR = 3\n"})
        self.assertEqual(resultado.testes, ["scripts/test_dinamico.py", "scripts/test_meio.py"])

    def test_pacote_rodado_como_comando_alcanca_o_main(self):
        self.base = self.commit(
            {
                "scripts/pacote/__main__.py": "from scripts import folha\n",
                "scripts/test_comando.py": 'COMANDO = ["python", "-m", "scripts.pacote"]\n',
                "scripts/test_dentro.py": 'ALVO = "scripts.pacote.dentro"\n',
                "scripts/test_nome.py": 'ALVO = "scripts.pacote.nada"\n',
            }
        )
        resultado = self.calcular({"scripts/folha.py": "VALOR = 3\n"})
        self.assertEqual(resultado.testes, ["scripts/test_comando.py", "scripts/test_meio.py"])

    def test_dependencia_que_passa_por_script_de_outra_linguagem(self):
        self.base = self.commit(
            {
                "ponte/aviso.ts": 'import { x } from "./lib/chama.ts";\n',
                "ponte/lib/chama.ts": 'run("python", ["scripts/folha.py"]);\n',
                "ponte/test_falso.ts": 'run("scripts/folha.py");\n',
                "ponte/roda.sh": "python -m scripts.folha\n",
                "ponte/vizinho.js": 'run("scripts/pacote/vizinho.py");\n',
                "scripts/test_ponte.py": 'ALVO = RAIZ / "ponte" / "aviso.ts"\n',
                "scripts/test_roda.py": 'ALVO = "ponte/roda.sh"\n',
                "scripts/test_pelo_init.py": 'ALVO = "ponte/vizinho.js"\n',
            }
        )
        folha = self.calcular({"scripts/folha.py": "VALOR = 3\n"})
        self.assertEqual(folha.testes, ["scripts/test_meio.py", "scripts/test_ponte.py", "scripts/test_roda.py"])
        self.base = self.git("rev-parse", "HEAD").strip()
        self.assertIn("scripts/test_pelo_init.py", self.calcular({"scripts/pacote/dentro.py": "VALOR = 1\n"}).testes)

    def test_codigo_dentro_de_texto(self):
        self.base = self.commit(
            {
                "scripts/test_codigo.py": 'CODIGO = """\n    from scripts import folha\n    """\n',
                "scripts/test_carrega.py": 'CODIGO = "import x; x.import_module(NOME)"\n',
                "scripts/test_prosa.py": 'TEXTO = "import folha para o teste"\n',
            }
        )
        resultado = self.calcular({"scripts/folha.py": "VALOR = 3\n"})
        self.assertEqual(
            resultado.testes, ["scripts/test_carrega.py", "scripts/test_codigo.py", "scripts/test_meio.py"]
        )

    def test_so_o_teste_que_lista_pasta_entra_sempre(self):
        self.base = self.commit(
            {
                "scripts/lista.py": 'PASTA.glob("*.json")\n',
                "scripts/test_lista.py": "from scripts import lista\n",
                "scripts/test_varre.py": 'PASTA.glob("*.json")\n',
            }
        )
        resultado = self.calcular({"scripts/folha.py": "VALOR = 3\n"})
        self.assertEqual(resultado.testes, ["scripts/test_meio.py", "scripts/test_varre.py"])


class Completa(Repositorio):
    def test_renome(self):
        self.git("mv", "scripts/folha.py", "scripts/nova.py")
        self.assert_completa(self.calcular({}), "renome")

    def test_exclusao(self):
        (self.raiz / "scripts/folha.py").unlink()
        self.assert_completa(self.calcular({}), "exclusão")

    def test_arquivo_de_configuracao(self):
        self.assert_completa(self.calcular({"config.json": "[]\n"}), "config.json")

    def test_configuracao_em_python(self):
        self.assert_completa(self.calcular({"scripts/pacote/__init__.py": ""}), "configuração")

    def test_arquivo_que_nenhum_teste_alcanca(self):
        self.assert_completa(self.calcular({"scripts/solto.py": ""}), "nenhum teste")

    def test_arquivo_ilegivel(self):
        resultado = self.calcular({"scripts/folha.py": "def (\n", "scripts/outro.py": "def (\n"})
        self.assert_completa(resultado, "erro de sintaxe: scripts/folha.py erro de sintaxe: scripts/outro.py")

    def test_nenhuma_mudanca(self):
        self.assert_completa(self.calcular({}), "nenhum arquivo")

    def test_mudanca_de_modo(self):
        self.git("update-index", "--chmod=+x", "scripts/folha.py")
        self.git("commit", "-qm", "modo")
        cabeca = self.git("rev-parse", "HEAD").strip()
        self.assert_completa(sombra_testes.calcular(self.raiz, self.base, cabeca), "modo")

    def test_execucao_completa_nao_deixa_escape(self):
        resultado = self.calcular({"config.json": "[]\n"}, ["scripts.test_outro.T.test_b"])
        self.assertEqual(resultado.escapes, [])


class Falhas(Repositorio):
    def test_falha_sem_teste_conhecido_e_escape(self):
        falhas = ["unittest.loader._FailedTest.test_x", "scripts.test_meio_extra.T.test_a", "scripts/test_meio.py"]
        resultado = self.calcular({"scripts/folha.py": "VALOR = 3\n"}, falhas)
        self.assertEqual(resultado.escapes, falhas[:2])

    def test_teste_que_nao_carregou_segue_a_selecao_do_arquivo(self):
        falhas = [f"ERROR: {n} (unittest.loader._FailedTest.{n})" for n in ("scripts.test_outro", "scripts.test_meio")]
        resultado = self.calcular({"scripts/folha.py": "VALOR = 3\n"}, falhas)
        self.assertEqual(resultado.escapes, falhas[:1])

    def test_falha_de_um_entre_varios_escolhidos_nao_e_escape(self):
        resultado = self.calcular({"scripts/pacote/dentro.py": "VALOR = 1\n"}, ["scripts.test_vizinho.T.test_a"])
        self.assertEqual(len(resultado.testes), 2)
        self.assertEqual(resultado.escapes, [])


class Comando(Repositorio):
    def rodar(self, *args):
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(saida):
            codigo = sombra_testes.main([*args, "--raiz", str(self.raiz)])
        return codigo, saida.getvalue()

    def test_imprime_selecao_e_escapes(self):
        cabeca = self.commit({"scripts/folha.py": "VALOR = 3\n"})
        falhas = self.raiz / "falhas.txt"
        falhas.write_text("\nscripts.test_outro.T.test_b\n", encoding="utf-8")
        codigo, saida = self.rodar(self.base, cabeca, "--falhas", str(falhas))
        self.assertEqual(codigo, 0)
        self.assertEqual(
            json.loads(saida),
            {
                "completa": False,
                "motivos": [],
                "testes": ["scripts/test_meio.py"],
                "escapes": ["scripts.test_outro.T.test_b"],
            },
        )

    def test_commit_inexistente_falha(self):
        codigo, saida = self.rodar(self.base, "nao-existe")
        self.assertEqual(codigo, 2)
        self.assertIn("nao-existe", saida)


if __name__ == "__main__":
    unittest.main()
