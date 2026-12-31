import os
import shlex
import shutil
import subprocess
import sys
from unittest import mock

from scripts.mutar import aqui, ordem, processos, relatorio
from scripts.mutar.apoio_de_teste_mutar import Repo

FONTE = "def vale(a, b):\n    return a < b\n"
TESTE = """import unittest
from pathlib import Path
from m import vale

class T(unittest.TestCase):
    def test_a(self):
        self.assertTrue(vale(1, 2))
"""


class Isolamento(Repo):
    def setUp(self):
        super().setUp()
        self.copia = self.pasta / "copia-0"
        self.comando = aqui.comando_em_ordem("m.py", ["test_m.py"])
        ambiente = mock.patch.dict(os.environ, {ordem.PASTA: str(self.pasta)})
        ambiente.start()
        self.addCleanup(ambiente.stop)

    def executar(self, op):
        alvo = self.copia / "m.py"
        alvo.write_text(FONTE.replace("<", op))
        os.utime(alvo, (1700000000, 1700000000))
        codigo, _, mensagem = aqui.sem_mutante(self.copia, self.comando)
        if codigo:
            self.assertIn("AssertionError: False is not true", mensagem)
        return codigo

    def test_ambiente_nao_autoriza_pular_restauracao_nem_em_pasta_com_nome_de_sandbox(self):
        self.commitar(m=FONTE, test_m=TESTE)
        self.copia = self.copia / ".stryker-tmp" / "sandbox-abc"
        aqui.copiar(self.raiz, self.copia)
        novo = self.copia / "resto.tmp"
        novo.touch()
        with mock.patch.dict(os.environ, {"MUTAR_STRYKER": "1", "STRYKER_ACTIVE_MUTANT": "1"}):
            self.assertEqual(self.executar("<"), 0)
            self.assertFalse(novo.exists())
            (self.copia / ".git/mutar-origem").unlink()
            codigo, _, mensagem = aqui.sem_mutante(self.copia, self.comando)
            self.assertNotEqual(codigo, 0)
            self.assertIn("mutar-origem", mensagem)

    def test_nome_que_ordena_antes_da_opcao_nao_ativa_o_sandbox(self):
        nome = "!local/test_m.py"
        self.escrever(nome, TESTE)
        self.commitar(m=FONTE)
        aqui.copiar(self.raiz, self.copia)
        with self.assertRaises(TypeError):
            aqui.comando_em_ordem("m.py", [nome], self.copia)
        comando = aqui.comando_em_ordem("m.py", [nome])
        codigo, _, mensagem = aqui.sem_mutante(self.copia, comando)
        self.assertEqual(codigo, 0, mensagem)
        self.assertTrue((self.copia / ".git/mutar-em-teste").exists())

    def test_contexto_do_stryker_nao_serve_fora_do_sandbox_da_copia_indicada(self):
        self.commitar(m=FONTE, test_m=TESTE)
        comando = aqui.comando_em_ordem("m.js", ["test_m.py"], stryker=self.copia)
        for caminho in (
            "copia-0/.stryker-tmp/errado",
            "copia-1/.stryker-tmp/sandbox-abc",
            "a/.stryker-tmp/sandbox-abc",
        ):
            pasta = self.pasta / caminho
            pasta.mkdir(parents=True)
            codigo, _, mensagem = aqui.sem_mutante(pasta, comando)
            self.assertNotEqual(codigo, 0)
            self.assertIn("fora do sandbox", mensagem)

    def test_sandbox_do_stryker_tem_cache_privado_e_nao_limpa_a_mae(self):
        self.escrever("m.js", "1")
        self.commitar(
            m=FONTE,
            test_m=TESTE.replace(
                "        self.assertTrue",
                '        Path("m.js").read_text()\n        Path("resto").touch()\n        self.assertTrue',
            ),
        )
        self.escrever("m.js", "2")

        def medir(pedido):
            marca = pedido.copia / "so-na-mae"
            marca.touch()
            pasta = pedido.copia / ".stryker-tmp/sandbox-abc"
            pasta.mkdir(parents=True)
            for nome in ("m.js", "test_m.py"):
                shutil.copyfile(pedido.copia / nome, pasta / nome)
            for prefixo in ("", str(self.pasta / "cache")):
                for caso in ((">", "<", 0), ("<", ">", 1)):
                    with (
                        self.subTest(prefixo=prefixo, caso=caso),
                        mock.patch.dict(os.environ, {"PYTHONPYCACHEPREFIX": prefixo}),
                    ):
                        self.conferir_cache(pasta, pedido.comando, caso)
            self.assertTrue(marca.exists())
            self.assertFalse((pedido.copia / "resto").exists())
            return 0, []

        dados = aqui.rodar(self.raiz, "HEAD", medir, aqui.Limites(processos=1))
        self.assertEqual(dados["problemas"], [])

    def conferir_cache(self, pasta, comando, caso):
        velho, novo, esperado = caso
        alvo = pasta / "m.py"
        alvo.write_text(FONTE.replace("<", velho))
        os.utime(alvo, (1700000000, 1700000000))
        subprocess.run([sys.executable, "-c", "import py_compile; py_compile.compile('m.py')"], cwd=pasta, check=True)
        alvo.write_text(FONTE.replace("<", novo))
        os.utime(alvo, (1700000000, 1700000000))
        codigo, _, mensagem = aqui.sem_mutante(pasta, comando)
        self.assertEqual(codigo, esperado, mensagem)
        if esperado:
            self.assertIn("AssertionError: False is not true", mensagem)
        self.assertFalse((pasta / "resto").exists())

    def test_python_do_stryker_grava_ao_lado_do_teste_so_na_copia_e_preserva_link(self):
        pasta = self.copia / ".stryker-tmp/sandbox-abc"
        pasta.mkdir(parents=True)
        dependencia = self.pasta / "dependencia.js"
        dependencia.write_text("module.exports = 42")
        (pasta / "m.js").write_text("module.exports = require('./dep.js')")
        (pasta / "dep.js").symlink_to(dependencia)
        (pasta / "test_m.py").write_text(
            """import unittest
from pathlib import Path

class T(unittest.TestCase):
    def test_m(self):
        aqui = Path(__file__).parent.resolve()
        (aqui / "resto").touch()
        self.assertEqual(aqui, Path.cwd())
        self.assertIn("./dep.js", Path("m.js").read_text())
        self.assertTrue(Path("dep.js").is_symlink())
        self.assertEqual(Path("dep.js").read_text(), "module.exports = 42")
"""
        )
        comando = aqui.comando_em_ordem("m.js", ["test_m.py"], stryker=self.copia)
        codigo, _, mensagem = aqui.sem_mutante(pasta, comando)
        self.assertFalse((pasta / "resto").exists(), mensagem)
        self.assertEqual(codigo, 0, mensagem)
        self.assertEqual(dependencia.read_text(), "module.exports = 42")

    def test_sandbox_separa_execucoes_e_linguagens_e_remove_as_copias(self):
        pasta = self.copia / ".stryker-tmp/sandbox-abc"
        pasta.mkdir(parents=True)
        (pasta / "m.js").write_text("module.exports = 42")
        (pasta / "test_m.py").write_text(
            "import unittest, pathlib\nclass T(unittest.TestCase):\n"
            "    def test_m(self):\n"
            "        pathlib.Path('resto').mkdir()\n"
            "        pathlib.Path('../registro-python-' + pathlib.Path.cwd().name).touch()\n"
        )
        (pasta / "m.test.cjs").write_text(
            "const fs = require('node:fs'); require('node:assert').equal(require('./m.js'), 42);"
            "fs.mkdirSync('resto'); fs.writeFileSync('../registro-node-' + require('node:path').basename(process.cwd()), '');"
        )
        for testes in (["test_m.py", "m.test.cjs"], ["m.test.cjs"]):
            comando = aqui.comando_em_ordem("m.js", testes, stryker=self.copia)
            feitos = processos.rodar([(["sh", "-c", comando], pasta)] * 2, float("inf"))
            self.assertEqual([f.codigo for f in feitos], [0, 0], [f.saida for f in feitos])
        self.assertFalse((pasta / "resto").exists())
        self.assertEqual(len(list(pasta.parent.glob("registro-python-*"))), 2)
        self.assertEqual(len(list(pasta.parent.glob("registro-node-*"))), 4)
        self.assertEqual([p for p in pasta.parent.iterdir() if p.is_dir()], [pasta])

    def test_descendente_no_controle_interrompe_o_arquivo_sem_creditar_mortes(self):
        self.commitar(m="pass\n", test_m=TESTE)
        self.escrever("m.py", FONTE)
        falha = processos.FalhaDeProcesso("PID 125 (servidor)")
        with mock.patch.object(processos, "rodar_motores", side_effect=falha):
            dados = aqui.rodar(self.raiz, "HEAD", limites=aqui.Limites(processos=1))
        self.assertIn("medição interrompida em m.py: PID 125 (servidor)", dados["problemas"])
        self.assertEqual(dados["mutantes"], [])
        self.assertEqual(relatorio.codigo_de_saida(dados), 1)

    def test_sem_marca_da_copia_nao_apaga_nada(self):
        self.commitar(m=FONTE)
        self.escrever("meu.tmp", "fora")
        with self.assertRaises(FileNotFoundError):
            ordem.restaurar(self.raiz, "m.py")
        self.assertEqual((self.raiz / "meu.tmp").read_text(), "fora")

    def test_restaurar_ignora_git_index_file_de_outro_repositorio(self):
        self.commitar(m=FONTE, test_m=TESTE)
        aqui.copiar(self.raiz, self.copia)
        outro = self.pasta / "outro"
        limpo = {nome: valor for nome, valor in os.environ.items() if not nome.startswith("GIT_")}
        subprocess.run(["git", "init", "-q", str(outro)], env=limpo, check=True)
        (outro / "alheio.txt").write_text("alheio")
        subprocess.run(["git", "-C", str(outro), "add", "alheio.txt"], env=limpo, check=True)
        indice = outro / ".git/index"
        antes = indice.read_bytes()
        (self.copia / "m.py").write_text("mutante")
        (self.copia / "test_m.py").write_text("resto")
        with mock.patch.dict(os.environ, {"GIT_INDEX_FILE": str(indice)}):
            ordem.restaurar(self.copia, "m.py")
        self.assertEqual(indice.read_bytes(), antes)
        self.assertEqual((self.copia / "m.py").read_text(), "mutante")
        self.assertEqual((self.copia / "test_m.py").read_text(), TESTE)

    def test_copia_nao_inclui_cache_mesmo_quando_o_git_conhece_o_arquivo(self):
        self.escrever("modulo.pyc", "velho")
        self.escrever("__pycache__/outro", "velho")
        self.commitar(m=FONTE)
        aqui.copiar(self.raiz, self.copia)
        self.assertFalse((self.copia / "modulo.pyc").exists())
        self.assertFalse((self.copia / "__pycache__").exists())
        self.assertTrue((self.copia / "m.py").exists())

    def test_restaura_rastreado_e_apaga_novo_e_ignorado_sem_perder_dependencia(self):
        self.escrever("estado.txt", "ok")
        self.escrever(".gitignore", "*.ignorado\nnode_modules/\n")
        self.escrever("scripts/freios/node_modules/dep", "original")
        teste = TESTE.replace(
            "        self.assertTrue",
            """        f = Path("estado.txt")
        self.assertEqual(f.read_text(), "ok")
        self.assertEqual(Path("scripts/freios/node_modules/dep").read_text(), "original")
        for novo in ("estado.tmp", "estado.ignorado"):
            self.assertFalse(Path(novo).exists())
            Path(novo).touch()
        f.write_text("resto")
        self.assertTrue""",
        )
        self.commitar(m=FONTE, test_m=teste)
        aqui.copiar(self.raiz, self.copia)
        self.assertEqual(self.executar(">"), 1)
        self.assertEqual(self.executar("!="), 0)
        self.assertEqual((self.raiz / "estado.txt").read_text(), "ok")

    def test_escrita_na_dependencia_externa_invalida_o_lote_sem_apagar_o_destino(self):
        self.commitar(m="pass\n")
        self.escrever("m.py", FONTE)
        self.escrever("test_m.py", TESTE)
        self.escrever(".gitignore", "node_modules/\n")
        nome = "scripts/freios/node_modules/pacote/dep"
        self.escrever(nome, "original")

        def sujar(pedido):
            (pedido.copia / nome).write_text("resto")
            return 1, [{"arquivo": "m.py", "estado": "morto"}]

        dados = aqui.rodar(self.raiz, "HEAD", sujar, aqui.Limites(processos=1))
        self.assertIn("m.py: dependências externas alteradas", dados["problemas"][0])
        self.assertEqual(dados["mutantes"], [])
        self.assertEqual((self.raiz / nome).read_text(), "resto")

    def test_links_internos_nao_incluem_o_destino_externo_na_conferencia(self):
        externo = self.pasta / "externo"
        externo.mkdir()
        alvo = externo / "modulo"
        alvo.write_text("original")
        pasta = self.raiz / "scripts/freios/node_modules"
        pasta.mkdir(parents=True)
        link = pasta / "link"
        link.symlink_to(alvo)
        (pasta / "pasta").symlink_to(externo)
        antes = aqui._dependencias(self.raiz)
        link.write_text("fora")
        (pasta / "pasta" / "novo").touch()
        self.assertEqual(alvo.read_text(), "fora")
        self.assertTrue((externo / "novo").exists())
        self.assertEqual(aqui._dependencias(self.raiz), antes)
        self.assertIn(str(link), antes[0][2])
        link.unlink()
        self.assertNotEqual(aqui._dependencias(self.raiz), antes)

    def test_laco_e_link_quebrado_sao_conferidos_sem_seguir_os_destinos(self):
        pasta = self.raiz / "scripts/mutar/node_modules"
        pasta.mkdir(parents=True)
        (pasta / "laco").symlink_to("laco")
        (pasta / "quebrado").symlink_to("nao-existe")
        antes = aqui._dependencias(self.raiz)
        self.assertEqual(set(antes[0][2]), {str(pasta / "laco"), str(pasta / "quebrado")})
        (pasta / "laco").unlink()
        self.assertNotEqual(aqui._dependencias(self.raiz), antes)

    def test_falha_do_git_no_mutante_reprova_sem_creditar_a_morte(self):
        self.commitar(m="pass\n")
        self.escrever("m.py", FONTE)
        self.escrever("test_m.py", TESTE)
        git = self.pasta / "git"
        real = shlex.quote(shutil.which("git"))
        git.write_text(
            f'#!/bin/sh\nfor arg do\n  if [ "$arg" = "$FALHAR" ]; then exit 77; fi\ndone\nexec {real} "$@"\n'
        )
        git.chmod(0o755)
        for etapa in ("clean", "restore"):
            with self.subTest(etapa=etapa):
                self.conferir_falha(etapa)

    def conferir_falha(self, etapa):
        def motor(pedido):
            env = {"PATH": f"{self.pasta}:{os.environ['PATH']}", "FALHAR": etapa}
            alvo = pedido.copia / pedido.arquivo
            alvo.write_text(FONTE.replace("<", ">"))
            try:
                with mock.patch.dict(os.environ, env):
                    codigo, _, _ = aqui.sem_mutante(pedido.copia, pedido.comando)
            finally:
                alvo.write_text(FONTE)
            self.assertNotEqual(codigo, 0)
            return 1, [{"arquivo": "m.py", "estado": "morto", "codigo": "<", "mutacao": ">"}]

        dados = aqui.rodar(self.raiz, "HEAD", motor, aqui.Limites(processos=1))
        self.assertEqual(dados["mutantes"], [])
        self.assertEqual(relatorio.codigo_de_saida(dados), 1)
        texto = relatorio.texto(dados)
        self.assertIn("REPROVADO: medição interrompida em m.py: falha ao restaurar a cópia", texto)
        self.assertIn(etapa, texto)
        self.assertIn("77", texto)

    def test_cache_externo_nao_inverte_resultados_nem_e_apagado(self):
        self.commitar(m=FONTE, test_m=TESTE)
        aqui.copiar(self.raiz, self.copia)
        for link in (False, True):
            for antes, agora, esperado in (("<", ">", 1), (">", "+", 0)):
                with self.subTest(link=link, op=agora):
                    self.cache_externo(link, antes)
                    self.assertEqual(self.executar(agora), esperado)
                    self.assertEqual(self.cache.read_bytes(), self.bytes)

    def cache_externo(self, link, op):
        pasta = self.pasta / f"fora-{link}-{op}"
        pasta.mkdir()
        os.environ.pop("PYTHONPYCACHEPREFIX", None)
        if link:
            cache = self.copia / "__pycache__"
            cache.unlink(missing_ok=True)
            cache.symlink_to(pasta)
        else:
            os.environ["PYTHONPYCACHEPREFIX"] = str(pasta)
        alvo = self.copia / "m.py"
        alvo.write_text(FONTE.replace("<", op))
        os.utime(alvo, (1700000000, 1700000000))
        env = os.environ.copy()
        env.pop("PYTHONDONTWRITEBYTECODE", None)
        subprocess.run([sys.executable, "-c", "import m"], cwd=self.copia, env=env, check=True)
        self.cache = next(pasta.rglob("m.*.pyc"))
        self.bytes = self.cache.read_bytes()
