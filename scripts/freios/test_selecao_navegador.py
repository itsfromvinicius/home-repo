import io
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.freios import navegador

FLUXOS = Path(navegador.RAIZ, ".github", "workflows")
DEFEITOS_NO_X = (
    "scripts/posts_x/site.py",
    "scripts/posts_x/mao.html",
    "scripts/posts_x/desfazer_falso.mjs",
    "scripts/coletor/x.py",
    "scripts/video/votar.py",
    "scripts/video/requirements.txt",
    "scripts/freios/navegador.py",
    "scripts/freios/partes.py",
    "scripts/freios/nucleos.py",
    "scripts/freios/contexto.py",
    "scripts/freios/tempos.json",
    ".github/workflows/freios.yml",
    "scripts/pasta_nova/x.py",
)


class SoLigaPeloQueOsTestesAbrem(unittest.TestCase):
    def test_defeito_plantado_em_cada_tipo_coberto_liga_o_navegador(self):
        for arquivo in DEFEITOS_NO_X:
            with self.subTest(arquivo=arquivo):
                self.assertTrue(navegador.precisa(["docs/a.md", arquivo]))

    def test_o_que_o_job_do_navegador_instala_liga_o_navegador(self):
        fluxo = (FLUXOS / "freios.yml").read_text(encoding="utf-8")
        job = fluxo.split("\n  navegador:\n")[1].split("\n\n")[0]
        instalados = re.findall(r"-r (\S+)", job)
        for pasta in re.findall(r"npm ci .*--prefix (\S+)", job):
            instalados += [f"{pasta}/package.json", f"{pasta}/package-lock.json"]
        self.assertEqual(len(instalados), 4)
        for arquivo in instalados:
            with self.subTest(arquivo=arquivo):
                self.assertTrue(navegador.precisa([arquivo]))

    def test_a_conferencia_ensina_a_lista_dos_freios(self):
        resultado = unittest.TestResult()
        navegador.conferir_o_que_abre({"scripts/freios/graves.py"}).run(resultado)
        self.assertIn("ponha em DOS_FREIOS", resultado.failures[0][1])

    def test_modulo_compilado_coberto_nao_acusa_na_conferencia(self):
        compilado = Path(navegador.RAIZ, "scripts/freios/__pycache__/saida_utf8.cpython-312.pyc")
        self.assertEqual(navegador.tocados("open", (str(compilado), "r", 0)), set())

    def test_freios_e_fluxos_que_os_testes_nao_abrem_nao_ligam_nada(self):
        fora = ["scripts/freios/graves.py", "scripts/freios/test_workflows.py", "scripts/freios/fronteiras.json"]
        fora += [".github/workflows/fabrica.yml", ".github/workflows/registro-da-pr.yml"]
        fora += [".github/PULL_REQUEST_TEMPLATE.md", "scripts/stress/banca.py", "scripts/ensaio_de_agente/agente.py"]
        fora += ["scripts/observabilidade/test_fabrica.py"]
        self.assertEqual(navegador.decidir(fora)[0], "navegador=nao\nrobo=nao")


class AMarcaDoQueCadaJobCobre(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name).resolve()
        self.git("init", "-q")
        self.commitar("scripts/posts_x/a.py", "1")

    def git(self, *args):
        limpo = {nome: valor for nome, valor in os.environ.items() if not nome.startswith("GIT_")}
        nome = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.hooksPath=/dev/null"]
        subprocess.run(["git", *nome, *args], cwd=self.pasta, env=limpo, capture_output=True, check=True)

    def commitar(self, arquivo, texto):
        (self.pasta / arquivo).parent.mkdir(parents=True, exist_ok=True)
        (self.pasta / arquivo).write_text(texto, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", arquivo)

    def test_so_muda_quando_o_conteudo_coberto_muda(self):
        antes = navegador.marcas(self.pasta)
        self.commitar("docs/a.md", "x")
        self.assertEqual(navegador.marcas(self.pasta), antes)
        self.commitar("scripts/posts_x/a.py", "2")
        depois = navegador.marcas(self.pasta)
        self.assertNotEqual(depois["navegador"], antes["navegador"])
        self.assertEqual(depois["robo"], antes["robo"])
        self.commitar("scripts/robo_facebook/b.py", "1")
        self.assertNotEqual(navegador.marcas(self.pasta)["robo"], depois["robo"])

    def test_o_comando_da_selecao_entrega_as_marcas_ao_fluxo(self):
        dadas = {"navegador": "abc", "robo": "def"}
        with (
            mock.patch.object(navegador, "marcas", return_value=dadas),
            mock.patch.dict(os.environ, BASE=""),
            mock.patch("sys.stdout", new_callable=io.StringIO) as saida,
            mock.patch("sys.stderr", new_callable=io.StringIO),
        ):
            self.assertEqual(navegador.main([]), 0)
        self.assertEqual(saida.getvalue(), "navegador=sim\nrobo=sim\nnavegador_marca=abc\nrobo_marca=def\n")

    def test_sem_git_a_selecao_falha_em_vez_de_dar_marca_vazia(self):
        with (
            tempfile.TemporaryDirectory() as vazia,
            mock.patch.dict(os.environ, GIT_CEILING_DIRECTORIES=str(Path(vazia).resolve().parent)),
            self.assertRaises(subprocess.CalledProcessError),
        ):
            navegador.marcas(Path(vazia).resolve())


class OFluxo(unittest.TestCase):
    def setUp(self):
        self.texto = (FLUXOS / "freios.yml").read_text(encoding="utf-8")

    def job(self, nome):
        return self.texto.split(f"\n  {nome}:\n")[1].split("\n\n")[0]

    def test_roda_tudo_uma_vez_por_dia(self):
        self.assertRegex(self.texto, r'\n  schedule:\n    - cron: "\d+ \d+ \* \* \*"\n')
        self.assertIn("github.event_name == 'schedule' && 'diaria'", self.texto)

    def test_na_main_pula_so_o_que_ja_passou_com_o_mesmo_conteudo(self):
        selecao, verde = self.job("selecao"), self.job("verde")
        self.assertIn("    needs: [selecao, navegador, robo]\n", verde)
        self.assertIn("github.event_name != 'pull_request'", verde)
        for nome in ("navegador", "robo"):
            with self.subTest(job=nome):
                self.assertIn(f"key: verde-{nome}-${{{{ steps.cobertura.outputs.{nome}_marca }}}}", selecao)
                decide = f"steps.verde_{nome}.outputs.cache-hit == 'true' && 'nao' || steps.cobertura.outputs.{nome}"
                self.assertIn(f"{nome}: ${{{{ {decide} }}}}", selecao)
                self.assertIn(f"if: needs.{nome}.result == 'success'", verde)
                self.assertIn(f"key: verde-{nome}-${{{{ needs.selecao.outputs.{nome}_marca }}}}", verde)
        self.assertEqual(selecao.count("if: github.event_name == 'push'\n"), 2)
        self.assertEqual(selecao.count("lookup-only: true"), 2)


if __name__ == "__main__":
    unittest.main()
