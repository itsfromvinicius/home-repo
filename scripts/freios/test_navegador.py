import io
import os
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

from scripts.freios import navegador, partes

QUANTAS = 5


class QuandoRoda(unittest.TestCase):
    def test_roda_se_um_so_arquivo_pode_ser_coberto(self):
        for arquivo in (
            "scripts/posts_x/site.py",
            "scripts/coletor/guarda.py",
            "scripts/video/votar.py",
            "scripts/freios/navegador.py",
            ".github/workflows/freios.yml",
            "scripts/video/requirements.txt",
            ".github/actions/preparar/action.yml",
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

    def test_na_duvida_roda(self):
        self.assertTrue(navegador.precisa([]))
        self.assertEqual(navegador.mudados(""), [])
        self.assertEqual(navegador.mudados("commit-que-nao-existe"), [])


class OQueCadaJobCobre(unittest.TestCase):
    def saidas(self, *arquivos):
        return dict(linha.split("=") for linha in navegador.decidir(list(arquivos))[0].splitlines())

    def test_so_docs_e_fluxos_de_agente_nao_rodam_nada(self):
        saidas = self.saidas("docs/freios.md", "docs/chefes/guia.md", ".github/workflows/agent-review.yml")
        self.assertEqual(saidas, {"navegador": "nao", "robo": "nao"})

    def test_cada_job_roda_so_com_o_que_cobre(self):
        self.assertEqual(self.saidas("scripts/posts_x/site.py"), {"navegador": "sim", "robo": "nao"})
        for arquivo in (
            "scripts/robo_facebook/postar.py",
            "scripts/coletor/guarda.py",
            "scripts/video/requirements.txt",
            "scripts/testes_sem_pulo.py",
            "scripts/__init__.py",
            "scripts/freios/aberturas.py",
            "scripts/freios/navegador.py",
            ".github/workflows/freios.yml",
        ):
            with self.subTest(arquivo=arquivo):
                self.assertEqual(self.saidas("docs/a.md", arquivo)["robo"], "sim")

    def test_o_robo_cobre_tudo_que_o_monitor_dele_importa(self):
        codigo = (
            "import sys; from scripts.freios import aberturas; "
            "print(*(m.__file__ for m in sys.modules.values() if getattr(m, '__file__', None)), sep='\\n')"
        )
        feito = subprocess.run([sys.executable, "-c", codigo], cwd=navegador.RAIZ, capture_output=True, text=True)
        self.assertEqual(feito.returncode, 0, feito.stderr)
        scripts = navegador.RAIZ / "scripts"
        importados = [Path(nome) for nome in feito.stdout.splitlines() if Path(nome).is_relative_to(scripts)]
        nomes = [arquivo.relative_to(navegador.RAIZ).as_posix() for arquivo in importados]
        self.assertIn("scripts/freios/partes.py", nomes)
        self.assertEqual([nome for nome in nomes if not navegador.do_robo(nome)], [])

    def test_lista_que_nao_deu_para_ler_roda_tudo(self):
        self.assertEqual(self.saidas(), {"navegador": "sim", "robo": "sim"})

    def test_o_aviso_diz_qual_nao_rodou(self):
        aviso = navegador.decidir(["scripts/posts_x/site.py"])[1]
        self.assertIn("o robô do Facebook NÃO rodou: nenhum dos 1 arquivos mudados", aviso)
        self.assertNotIn("os testes do X NÃO", aviso)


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

    def outro_dono(self):
        ambiente = {"GIT_TEST_ASSUME_DIFFERENT_OWNER": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        remendo = mock.patch.dict(os.environ, ambiente)
        remendo.start()
        self.addCleanup(remendo.stop)
        recusa = subprocess.run(["git", "status"], cwd=self.pasta, capture_output=True, text=True, check=False)
        self.assertIn("dubious ownership", recusa.stderr)

    def test_pasta_de_outro_dono_nao_faz_rodar_tudo(self):
        self.commitar("docs/decisoes.md")
        self.outro_dono()
        self.assertFalse(navegador.precisa(navegador.mudados(self.base, self.pasta.resolve())))

    def test_pasta_de_outro_dono_ainda_roda_o_que_mexe_no_x(self):
        self.commitar("scripts/posts_x/b.py")
        self.outro_dono()
        arquivos = navegador.mudados(self.base, self.pasta.resolve())
        self.assertEqual(arquivos, ["scripts/posts_x/b.py"])
        self.assertTrue(navegador.precisa(arquivos))

    def test_git_quebrado_roda_tudo_e_diz_o_motivo_em_uma_linha(self):
        with mock.patch("sys.stderr", new_callable=io.StringIO) as log:
            arquivos = navegador.mudados("commit-que-nao-existe", self.pasta)
        self.assertTrue(navegador.precisa(arquivos))
        self.assertEqual(log.getvalue().count("\n"), 1)
        self.assertIn("o git não leu o que a PR muda, então roda tudo: fatal:", log.getvalue())
        self.assertIn("commit-que-nao-existe", log.getvalue())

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
        self.assertEqual(sum(len({partes.modulo(t) for t in f}) for f in fatias), len(pesos))
        for fatia in fatias:
            self.assertTrue(fatia)
            self.assertLess(sum(pesos[m] for m in {partes.modulo(t) for t in fatia}), sum(pesos.values()) / 4)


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
        class Exemplo(unittest.TestCase):
            def runTest(self):
                pass

        outro = type("Outro", (Exemplo,), {"__module__": "outro"})
        casos = [Exemplo(), Exemplo(), outro()]
        with (
            mock.patch.object(sys, "addaudithook"),
            mock.patch.dict(os.environ, PARTE="1/1"),
            mock.patch.object(unittest.TestLoader, "discover", return_value=casos),
            mock.patch("sys.stderr", new_callable=io.StringIO) as log,
        ):
            suite = navegador.load_tests(None, None, None)
            self.assertEqual(list(partes.achatar(suite))[:-1], casos)
            resultado = suite.run(unittest.TestResult())
        self.assertTrue(resultado.wasSuccessful())
        self.assertEqual(resultado.testsRun, 4)
        marcas = [linha.split() for linha in log.getvalue().splitlines() if linha.startswith("tempo-de-modulo ")]
        self.assertEqual([m[1:3] for m in marcas], [["navegador", __name__], ["navegador", "outro"]])
        self.assertTrue(all(float(m[3]) >= 0 for m in marcas))
        self.assertFalse(partes.MEDIDO.search(log.getvalue()))

        with mock.patch.object(sys, "addaudithook") as gancho, mock.patch.dict(os.environ, {"PARTE": f"1/{QUANTAS}"}):
            testes = list(partes.achatar(navegador.load_tests(None, None, None)))
        self.assertEqual(testes[-1].id().rpartition(".")[2], "test_nada_que_a_lista_diz_nao_cobrir")
        ganchado = gancho.call_args.args[0]
        ganchado("open", (str(navegador.RAIZ / "scripts/crew.py"), "r", 0))
        resultado = unittest.TestResult()
        testes[-1].run(resultado)
        self.assertFalse(resultado.wasSuccessful())


class AConferenciaDeCadaJob(unittest.TestCase):
    def test_a_opcao_robo_confere_contra_a_lista_do_robo(self):
        from scripts.freios import aberturas

        with mock.patch.object(aberturas, "conferir", return_value=7) as conferir:
            self.assertEqual(aberturas.main(["--robo", "python", "x.py"]), 7)
            conferir.assert_called_with(["python", "x.py"], navegador.RAIZ, navegador.do_robo, "ponha em DO_ROBO")
            for comando in (["python", "x.py"], ["--a", "x"], ["-z", "x"]):
                with self.subTest(comando=comando):
                    aberturas.main(comando)
                    conferir.assert_called_with(comando, navegador.RAIZ)

    def test_acusa_pelo_que_o_job_cobre(self):
        from scripts.freios import aberturas

        abertos = {"scripts/robo_facebook/postar.py", "scripts/posts_x/site.py"}
        with (
            mock.patch.object(aberturas, "observar", return_value=(0, abertos)),
            mock.patch("sys.stderr", new_callable=io.StringIO) as log,
        ):
            self.assertEqual(aberturas.main(["--robo", "x"]), 1)
            self.assertIn("abriram scripts/posts_x/site.py: ponha em DO_ROBO", log.getvalue())
            self.assertNotIn("robo_facebook", log.getvalue())
            self.assertEqual(aberturas.main(["x"]), 0)


@unittest.skipUnless(sys.platform == "linux", "o job roda no Linux")
class OQueOsProcessosFilhosAbrem(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.raiz = Path(pasta.name)
        self.repo = self.raiz / "repo"
        self.scripts = self.repo / "scripts"
        self.scripts.mkdir(parents=True)
        self.crew = self.scripts / "crew.py"
        self.crew.touch()
        (self.scripts / "outro.py").touch()
        self.link = self.raiz / "atalho"
        self.link.symlink_to(self.crew)

    def executar(self, programa):
        rodar = (
            "from scripts.freios.aberturas import conferir; from pathlib import Path; import sys; "
            "sys.exit(conferir(sys.argv[2:], Path(sys.argv[1])))"
        )
        feito = subprocess.run(
            [sys.executable, "-c", rodar, self.repo, "sh", "-ec", programa],
            cwd=navegador.RAIZ,
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
        return feito.returncode, feito.stderr

    def test_acusa_o_que_qualquer_processo_abriu_da_lista(self):
        for leitor in (
            "cat scripts/crew.py",
            "cat ../atalho",
            "cd scripts; cat ../scripts/crew.py",
            """python3 -I -S -c 'open("scripts/crew.py").close()'""",
        ):
            with self.subTest(leitor=leitor):
                codigo, erro = self.executar(f"cat scripts/outro.py; {leitor}")
                self.assertEqual(codigo, 1)
                self.assertIn("scripts/crew.py", erro)

    def test_confere_ate_o_ultimo_descendente(self):
        programa = "cat scripts/outro.py; (sleep 0.2; cat scripts/crew.py) &"
        codigo, erro = self.executar(programa)
        self.assertEqual(codigo, 1)
        self.assertIn("scripts/crew.py", erro)

    def test_modulo_compilado_conta_como_o_fonte(self):
        cache = self.scripts / "__pycache__"
        cache.mkdir()
        (cache / "crew.cpython-312.pyc").touch()
        codigo, erro = self.executar("cat scripts/__pycache__/*.pyc")
        self.assertEqual(codigo, 1)
        self.assertIn("scripts/crew.py", erro)

    def test_so_confere_o_intervalo_dos_testes(self):
        self.crew.read_bytes()
        resultado = self.executar("ls scripts >/dev/null; test ! -f scripts/falta; cat scripts/outro.py")
        self.crew.read_bytes()
        self.assertEqual(resultado, (0, ""))

    def test_registro_sem_aberturas_do_repositorio_nao_passa(self):
        for programa in ("true", "cat /dev/null", "ls scripts >/dev/null"):
            with self.subTest(programa=programa):
                codigo, erro = self.executar(programa)
                self.assertNotEqual(codigo, 0)
                self.assertIn("nenhum arquivo", erro)

    def test_preserva_falha_dos_testes(self):
        self.assertEqual(self.executar("cat scripts/outro.py; exit 7")[0], 7)

    def test_mudanca_de_pasta_invalida_a_captura(self):
        for comando in ("mkdir scripts/fabrica; echo x > scripts/fabrica/a", "mv scripts renomeada"):
            with self.subTest(comando=comando):
                codigo, erro = self.executar(f"cat scripts/outro.py; {comando}")
                self.assertNotEqual(codigo, 0)
                self.assertIn("incompleta", erro)

    def test_abertura_de_arquivo_novo_na_pasta_existente(self):
        codigo, erro = self.executar("touch scripts/crew_novo.py")
        self.assertEqual(codigo, 1)
        self.assertIn("scripts/crew_novo.py", erro)

    def test_falha_ao_instalar_a_vigilia_nao_inicia_os_testes(self):
        from scripts.freios import aberturas

        with mock.patch.object(aberturas, "pastas", return_value=[self.raiz / "ausente"]), self.assertRaises(OSError):
            aberturas.conferir(["touch", "iniciou"], self.repo)
        self.assertFalse((self.repo / "iniciou").exists())

    def test_perda_de_eventos_invalida_a_captura(self):
        from scripts.freios import aberturas

        for mascara in (0x4000, 0x8000, 0x2000):
            with self.subTest(mascara=mascara), self.assertRaisesRegex(ValueError, "incompleta"):
                aberturas.arquivo({}, -1, mascara, b"")


if __name__ == "__main__":
    unittest.main()
