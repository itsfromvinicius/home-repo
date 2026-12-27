import os
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

from scripts.freios import navegador, partes

QUANTAS = 3


class QuandoRoda(unittest.TestCase):
    def test_roda_se_um_so_arquivo_pode_ser_coberto(self):
        for arquivo in (
            "scripts/posts_x/site.py",
            "scripts/coletor/guarda.py",
            "scripts/video/votar.py",
            "scripts/freios/navegador.py",
            ".github/workflows/freios.yml",
            "scripts/video/requirements.txt",
            "docs/pagina-de-voto.md",
            "scripts/__init__.py",
            "scripts/pasta_nova/x.py",
            "arquivo_novo.py",
        ):
            with self.subTest(arquivo=arquivo):
                self.assertTrue(navegador.precisa(["scripts/crew_fila.py", arquivo]))

    def test_nao_roda_quando_tudo_esta_fora_da_cobertura(self):
        fora = ["scripts/crew.py", "scripts/test_crew_fila.py", "docs/decisoes.md", ".agents/skills/pr/SKILL.md"]
        fora += ["scripts/mutar/__main__.py", "scripts/radar/README.md", ".sandcastle/package.json"]
        self.assertFalse(navegador.precisa(fora))

    def test_quando_nao_roda_diz_que_nao_rodou_e_por_que(self):
        self.assertEqual(navegador.decidir(["scripts/crew.py"])[0], "rodar=nao")
        self.assertIn("NÃO rodaram: nenhum dos 1 arquivos mudados", navegador.decidir(["scripts/crew.py"])[1])
        self.assertEqual(navegador.decidir([])[0], "rodar=sim")

    def test_na_duvida_roda(self):
        self.assertTrue(navegador.precisa([]))
        self.assertEqual(navegador.mudados(""), [])
        self.assertEqual(navegador.mudados("commit-que-nao-existe"), [])


class NoGit(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name)
        self.git("init", "-q")
        self.commitar("scripts/posts_x/a.py")
        self.base = self.git("rev-parse", "HEAD").strip()

    def git(self, *args):
        limpo = {nome: valor for nome, valor in os.environ.items() if not nome.startswith("GIT_")}
        nome = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.hooksPath=/dev/null"]
        return subprocess.run(
            ["git", *nome, *args], cwd=self.pasta, env=limpo, capture_output=True, text=True, check=True
        ).stdout

    def commitar(self, arquivo):
        (self.pasta / arquivo).parent.mkdir(parents=True, exist_ok=True)
        (self.pasta / arquivo).write_text(f"{arquivo}\n", encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", arquivo)

    def test_ve_so_o_que_a_pr_muda(self):
        self.commitar("docs/decisões.md")
        self.assertEqual(navegador.mudados(self.base, self.pasta), ["docs/decisões.md"])

    def test_arquivo_coberto_levado_para_fora_ainda_conta(self):
        (self.pasta / "wiki").mkdir()
        self.git("mv", "scripts/posts_x/a.py", "wiki/a.py")
        self.git("commit", "-q", "-m", "leva")
        self.assertTrue(navegador.precisa(navegador.mudados(self.base, self.pasta)))


class ASomaDasPartes(unittest.TestCase):
    def test_a_soma_roda_todos_os_testes_da_pasta_uma_vez(self):
        todos = list(
            partes.achatar(
                unittest.TestLoader().discover(str(navegador.RAIZ / navegador.PASTA), top_level_dir=str(navegador.RAIZ))
            )
        )
        fatias = [navegador.da_parte(todos, n, QUANTAS) for n in range(1, QUANTAS + 1)]
        self.assertEqual(sum((Counter(t.id() for t in f) for f in fatias), Counter()), Counter(t.id() for t in todos))
        medidos = {partes.modulo(t).rpartition(".")[2] for t in todos}
        self.assertLessEqual(set(navegador.SEGUNDOS), medidos)
        pesos = navegador.pesos(todos)
        for fatia in fatias:
            self.assertLess(sum(pesos[m] for m in {partes.modulo(t) for t in fatia}), sum(pesos.values()) * 0.4)


class OQueOsTestesAbrem(unittest.TestCase):
    def test_acusa_arquivo_que_a_lista_diz_nao_cobrir(self):
        crew = str(navegador.RAIZ / "scripts" / "crew.py")
        self.assertEqual(navegador.tocados("open", (crew, "r", 0)), {"scripts/crew.py"})
        self.assertEqual(
            navegador.tocados("subprocess.Popen", (sys.executable, [sys.executable, crew, "avise"], None, None)),
            {"scripts/crew.py"},
        )

    def test_nao_acusa_o_que_e_coberto_nem_o_que_e_de_fora_do_repo(self):
        self.assertEqual(navegador.tocados("open", (str(navegador.RAIZ / "scripts/posts_x/site.py"), "r", 0)), set())
        self.assertEqual(
            navegador.tocados("open", (3, "r", 0))
            | navegador.tocados("open", ("/tmp/scripts/crew.py", "r", 0))
            | navegador.tocados("import", ("x",)),
            set(),
        )

    def test_a_conferencia_reprova_quando_algo_foi_visto(self):
        for vistos, passou in ((set(), True), ({"scripts/crew.py"}, False)):
            with self.subTest(vistos=vistos):
                resultado = unittest.TestResult()
                navegador.conferir_o_que_abre(vistos).run(resultado)
                self.assertEqual(resultado.wasSuccessful(), passou)

    def test_a_rodada_dos_testes_chama_a_conferencia(self):
        with mock.patch.object(sys, "addaudithook") as gancho, mock.patch.dict(os.environ, {"PARTE": "1/3"}):
            testes = list(partes.achatar(navegador.load_tests(None, None, None)))
        self.assertEqual(testes[-1].id().rpartition(".")[2], "test_nada_que_a_lista_diz_nao_cobrir")
        ganchado = gancho.call_args.args[0]
        ganchado("open", (str(navegador.RAIZ / "scripts/crew.py"), "r", 0))
        resultado = unittest.TestResult()
        testes[-1].run(resultado)
        self.assertFalse(resultado.wasSuccessful())


class OQueOsProcessosFilhosAbrem(unittest.TestCase):
    def linha(self, caminho, modo="O_RDONLY|O_CLOEXEC"):
        return f'812 openat(AT_FDCWD</tmp>, "x", {modo}) = 3<{navegador.RAIZ}/{caminho}>\n'

    def test_acusa_o_que_qualquer_processo_abriu_da_lista(self):
        registro = self.linha("scripts/posts_x/site.py") + self.linha("scripts/crew.py")
        self.assertEqual(navegador.abertos(registro), {"scripts/crew.py"})
        cortada = f"812 <... openat resumed>) = 4<{navegador.RAIZ}/docs/decisoes.md>\n"
        self.assertEqual(navegador.abertos(registro + cortada), {"scripts/crew.py", "docs/decisoes.md"})

    def test_modulo_compilado_conta_como_o_fonte(self):
        registro = self.linha("scripts/__pycache__/crew.cpython-312.pyc")
        self.assertEqual(navegador.abertos(registro), {"scripts/crew.py"})

    def test_listar_pasta_e_arquivo_que_nao_existe_nao_acusam(self):
        registro = self.linha("scripts/fabrica/", "O_RDONLY|O_DIRECTORY") + self.linha("scripts/posts_x/site.py")
        registro += f'812 openat(AT_FDCWD</tmp>, "{navegador.RAIZ}/scripts/crew.py", O_RDONLY) = -1 ENOENT\n'
        self.assertEqual(navegador.abertos(registro), set())

    def test_registro_sem_nenhuma_abertura_do_repositorio_nao_passa(self):
        for registro in ("", '812 openat(AT_FDCWD</tmp>, "x", O_RDONLY) = 3</etc/hosts>\n'):
            with self.subTest(registro), self.assertRaises(ValueError):
                navegador.abertos(registro)

    def test_o_comando_reprova_dizendo_o_arquivo(self):
        with tempfile.TemporaryDirectory() as pasta:
            registro = Path(pasta) / "abriu.txt"
            registro.write_text(self.linha("scripts/crew.py"), encoding="utf-8")
            comando = [sys.executable, "-m", "scripts.freios.navegador", str(registro)]
            feito = subprocess.run(comando, cwd=navegador.RAIZ, capture_output=True, text=True, check=False)
        self.assertEqual(feito.returncode, 1)
        self.assertIn("scripts/crew.py", feito.stderr)


if __name__ == "__main__":
    unittest.main()
