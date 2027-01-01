import hashlib
import itertools
import os
import signal
import stat
import subprocess
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

from scripts import crew_pasta
from scripts.crew_pasta import pasta_temporaria
from scripts.test_crew import CrewCase, git


class Apagar(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="crew-pasta-")
        self.addCleanup(crew_pasta.apagar, self.tmp, True)

    def test_apaga_arquivo_so_de_leitura_e_um_repo_git(self):
        os.makedirs(os.path.join(self.tmp, "a", "b"))
        arquivo = os.path.join(self.tmp, "a", "b", "travado.txt")
        with open(arquivo, "w") as f:
            f.write("x")
        os.chmod(arquivo, stat.S_IREAD)
        subprocess.run(["git", "init", "-q", "--bare", os.path.join(self.tmp, "origem.git")], check=True)
        subprocess.run(
            ["git", "-C", os.path.join(self.tmp, "origem.git"), "hash-object", "-w", "--stdin"],
            input="conteudo",
            text=True,
            check=True,
            capture_output=True,
        )
        crew_pasta.apagar(self.tmp)
        self.assertFalse(os.path.exists(self.tmp))

    def test_caminho_que_nao_existe_nao_e_erro(self):
        crew_pasta.apagar(os.path.join(self.tmp, "nada"))

    def test_sem_tolerancia_o_erro_aparece(self):
        original = crew_pasta.shutil
        crew_pasta.shutil = types.SimpleNamespace(rmtree=self.falhar)
        self.addCleanup(setattr, crew_pasta, "shutil", original)
        with self.assertRaises(OSError):
            crew_pasta.apagar(self.tmp)
        crew_pasta.apagar(self.tmp, tolerante=True)
        self.assertTrue(os.path.exists(self.tmp))

    def falhar(self, *argumentos, **opcoes):
        raise PermissionError("em uso")


class NadaSobra(unittest.TestCase):
    def test_um_teste_do_crew_nao_deixa_a_pasta_no_temp(self):
        class Caso(CrewCase):
            def test_nada(self):
                self.commit(self.repo, "outro")

        caso = Caso("test_nada")
        resultado = caso.run()
        self.assertTrue(resultado.wasSuccessful(), resultado.errors + resultado.failures)
        self.assertFalse(os.path.exists(caso.tmp))

    def test_a_pasta_temporaria_some_no_fim_do_teste(self):
        class Caso(unittest.TestCase):
            def test_nada(self):
                self.pasta = pasta_temporaria(self, "crew-pasta-")
                os.makedirs(os.path.join(self.pasta, "x"))

        caso = Caso("test_nada")
        self.assertTrue(caso.run().wasSuccessful())
        self.assertFalse(os.path.exists(caso.pasta))


class AmbienteDaMaquina(unittest.TestCase):
    def test_o_crew_da_maquina_nao_vaza_para_o_teste_e_volta_no_fim(self):
        class Caso(CrewCase):
            def test_nada(self):
                self.visto = {
                    nome: os.environ.get(nome) for nome in ("CREW_CHIEF_EM", "CREW_CHIEF_AQUI", "CREW_STATE_FILE")
                }
                self.destino = self.crew.module("crew_empurrar").destino()

        with mock.patch.dict(os.environ, CREW_CHIEF_EM="vps", CREW_CHIEF_AQUI="1", CREW_STATE_FILE="x"):
            caso = Caso("test_nada")
            resultado = caso.run()
            self.assertEqual(os.environ["CREW_CHIEF_EM"], "vps")
        self.assertTrue(resultado.wasSuccessful(), resultado.errors + resultado.failures)
        self.assertEqual(caso.visto, dict(CREW_CHIEF_EM=None, CREW_CHIEF_AQUI=None, CREW_STATE_FILE=None))
        self.assertIsNone(caso.destino)


GANCHO = """#!/bin/sh
echo x >> '%(chamadas)s'
[ $(wc -l < '%(chamadas)s') -lt 2 ] && exit 0
sleep 0.3
echo tarde > '%(tarde)s'
exit 1
"""


def pedir_manutencao(repo):
    git(repo, "config", "maintenance.strategy", "gc")
    git(repo, "config", "gc.auto", "1")
    achados = 0
    for n in itertools.count():
        dado = "%d\n" % n
        if hashlib.sha1(("blob %d\0%s" % (len(dado), dado)).encode()).hexdigest().startswith("17"):
            subprocess.run(
                ["git", "-C", repo, "hash-object", "-w", "--stdin"],
                input=dado,
                text=True,
                check=True,
                capture_output=True,
            )
            achados += 1
            if achados == 3:
                return


SEM_CREWCASE = (
    "scripts.test_crew_remote.RemoteCrewTest.test_git_over_ssh_is_bounded_and_does_not_read_stdin",
    "scripts.test_crew_passar.Passar.test_entrega_do_dono_abre_a_pr_e_entra_na_fila",
    "scripts.test_crew_porta.MudancasCruas.test_le_do_git_so_o_que_a_pr_muda_com_o_nome_antigo_do_arquivo_movido",
    "scripts.test_crew_worktree.RamoQueSobrou.test_sem_ramo_antigo_nada_muda",
)


def manutencoes(rastro):
    with open(rastro, encoding="utf-8") as f:
        return [linha for linha in f.read().splitlines() if "maintenance run" in linha]


def rodar_no_crew(corpo):
    class Caso(CrewCase):
        def test_corpo(self):
            corpo(self)

    return Caso("test_corpo").run()


class GravacaoTardia(unittest.TestCase):
    def setUp(self):
        self.fora = pasta_temporaria(self, "crew-pasta-")

    def passar(self, corpo):
        resultado = rodar_no_crew(corpo)
        self.assertTrue(resultado.wasSuccessful(), resultado.errors + resultado.failures)

    def test_o_git_nao_grava_na_pasta_depois_de_devolver_o_comando(self):
        chamadas, tarde = os.path.join(self.fora, "chamadas"), os.path.join(self.fora, "tarde")

        def corpo(caso):
            pedir_manutencao(caso.repo)
            gancho = os.path.join(caso.repo, ".git", "hooks", "pre-auto-gc")
            with open(gancho, "w") as f:
                f.write(GANCHO % dict(chamadas=chamadas, tarde=tarde))
            os.chmod(gancho, 0o755)
            caso.commit(caso.repo, "outro")

        self.passar(corpo)
        time.sleep(1)
        self.assertFalse(os.path.exists(tarde), "o git gravou depois de devolver o comando")

    def test_montar_o_caso_e_empurrar_nao_soltam_manutencao(self):
        rastro = os.path.join(self.fora, "rastro")

        def corpo(caso):
            caso.commit(caso.repo, "outro")
            git(caso.repo, "push", "-q", "origin", "main")
            git(caso.repo, "fetch", "-q", "origin")

        with mock.patch.dict(os.environ, GIT_TRACE2=rastro):
            self.passar(corpo)
        self.assertEqual(manutencoes(rastro), [])

    def test_quem_usa_git_sem_o_crewcase_tambem_nao_solta_manutencao(self):
        for n, nome in enumerate(SEM_CREWCASE):
            rastro = os.path.join(self.fora, "rastro-%d" % n)
            resultado = unittest.TestResult()
            with self.subTest(nome), mock.patch.dict(os.environ, GIT_TRACE2=rastro):
                unittest.defaultTestLoader.loadTestsFromName(nome).run(resultado)
                self.assertEqual((resultado.testsRun, resultado.errors + resultado.failures), (1, []))
                self.assertEqual(manutencoes(rastro), [])


def grupo_sumiu(grupo, prazo=5):
    limite = time.monotonic() + prazo
    while True:
        try:
            os.killpg(grupo, 0)
        except ProcessLookupError:
            return True
        if time.monotonic() >= limite:
            return False
        time.sleep(0.02)


def rodar_e_esperar(comando, abertos):
    def corpo(caso):
        abertos.append(subprocess.Popen(comando))
        abertos[0].wait()

    return rodar_no_crew(corpo)


def rodar_e_soltar(comando, abertos, opcoes):
    return rodar_no_crew(lambda caso: abertos.append(subprocess.Popen(comando, **opcoes)))


class ProcessoEmSegundoPlano(unittest.TestCase):
    DORMIR = [sys.executable, "-c", "import time; time.sleep(60)", "marca-do-teste"]

    def test_processo_solto_reprova_dizendo_o_comando_e_e_encerrado(self):
        abertos = []
        resultado = rodar_no_crew(lambda caso: abertos.append(subprocess.Popen(self.DORMIR)))
        self.assertEqual(len(resultado.failures), 1, resultado.errors)
        self.assertIn("segundo plano sem declarar", resultado.failures[0][1])
        self.assertIn("marca-do-teste", resultado.failures[0][1])
        self.assertIsNotNone(abertos[0].returncode)

    @unittest.skipUnless(hasattr(os, "killpg"), "sem grupo de processos no Windows")
    def test_processo_deixado_por_um_shell_ou_por_um_neto_reprova_e_e_encerrado(self):
        dormir = "import subprocess, sys; subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], stdout=-3, stderr=-3)"
        for nome, comando in (("shell", ["sh", "-c", "sleep 60 &"]), ("neto", [sys.executable, "-c", dormir])):
            abertos = []
            with self.subTest(nome):
                resultado = rodar_e_esperar(comando, abertos)
                self.assertEqual(len(resultado.failures), 1, resultado.errors)
                self.assertIn("segundo plano sem declarar", resultado.failures[0][1])
                self.assertIn(repr(comando), resultado.failures[0][1])
                self.assertTrue(grupo_sumiu(abertos[0].pid))

    @unittest.skipUnless(hasattr(os, "killpg"), "sem grupo de processos no Windows")
    def test_o_que_um_processo_declarado_deixa_para_tras_fica_vivo(self):
        abertos = []

        def corpo(caso):
            abertos.append(subprocess.Popen(["sh", "-c", "sleep 60 &"]))
            caso.declarar_fundo(abertos[0])
            abertos[0].wait()

        resultado = rodar_no_crew(corpo)
        self.addCleanup(os.killpg, abertos[0].pid, signal.SIGKILL)
        self.assertTrue(resultado.wasSuccessful(), resultado.errors + resultado.failures)
        self.assertFalse(grupo_sumiu(abertos[0].pid, prazo=0))

    @unittest.skipUnless(hasattr(os, "killpg"), "sem grupo de processos no Windows")
    def test_quem_escolhe_a_propria_sessao_ou_grupo_abre_e_tambem_reprova_se_ficar_solto(self):
        escolhas = [dict(start_new_session=False), dict(preexec_fn=os.setsid)]
        if sys.version_info >= (3, 11):
            escolhas.append(dict(process_group=0))
        for escolha in escolhas:
            abertos = []
            with self.subTest(escolha):
                resultado = rodar_e_soltar(self.DORMIR, abertos, escolha)
                self.assertEqual((len(resultado.failures), resultado.errors), (1, []))
                self.assertIn("marca-do-teste", resultado.failures[0][1])
                self.assertIsNotNone(abertos[0].returncode)

    @unittest.skipUnless(hasattr(os, "killpg"), "sem grupo de processos no Windows")
    def test_o_grupo_tem_dois_decimos_de_segundo_para_sumir(self):
        casos = (
            ("some antes do prazo", [None, ProcessLookupError], [0, 0.19], False),
            ("sem permissão e depois some", [PermissionError, ProcessLookupError], [0, 0.19], False),
            ("continua no prazo", [None, None], [0, 0.19, 0.2], True),
        )
        for nome, respostas, relogio, vivo in casos:
            tempo = types.SimpleNamespace(monotonic=mock.Mock(side_effect=relogio), sleep=lambda _: None)
            with self.subTest(nome), mock.patch.object(crew_pasta, "time", tempo):
                with mock.patch.object(os, "killpg", side_effect=respostas):
                    self.assertEqual(crew_pasta.grupo_vivo(123), vivo)

    def test_quem_espera_o_processo_passa(self):
        resultado = rodar_no_crew(lambda caso: subprocess.Popen([sys.executable, "-c", "pass"]).wait())
        self.assertTrue(resultado.wasSuccessful(), resultado.errors + resultado.failures)

    def test_processo_declarado_passa_e_fica_com_quem_declarou(self):
        abertos = []

        def corpo(caso):
            abertos.append(subprocess.Popen(self.DORMIR))
            caso.declarar_fundo(abertos[0])

        resultado = rodar_no_crew(corpo)
        self.addCleanup(abertos[0].wait)
        self.addCleanup(abertos[0].kill)
        self.assertTrue(resultado.wasSuccessful(), resultado.errors + resultado.failures)
        self.assertIsNone(abertos[0].poll())
