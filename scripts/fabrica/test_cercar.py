import contextlib
import io
import json
import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.fabrica import cercar, selar

AQUI = Path(__file__).parent
FLUXOS = AQUI.parents[1] / ".github/workflows"


def modelo():
    return json.loads((AQUI / "claude-gerenciado.json").read_text(encoding="utf-8"))


class Cercar(unittest.TestCase):
    def setUp(self):
        self.raiz = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def test_edicao_so_nas_pastas_do_agente_e_em_tmp(self):
        permitido = cercar.cercar(modelo(), [str(self.raiz)], {})["permissions"]["allow"]
        self.assertNotIn("Edit", permitido)
        self.assertNotIn("Write", permitido)
        self.assertEqual(
            [f"Edit(/{self.raiz}/**)", "Edit(//tmp/**)"],
            [regra for regra in permitido if regra.startswith("Edit")],
        )
        self.assertIn("Bash", permitido)

    def test_pastas_vedadas_negadas_de_qualquer_partida(self):
        config = cercar.cercar(modelo(), [str(self.raiz)], {})
        negado = config["permissions"]["deny"]
        for pasta in (".githooks/", "scripts/freios/", ".github/", ".claude/"):
            self.assertIn(f"Edit(//**/{pasta}**)", negado)
        self.assertIn("Read(//proc/**)", negado)
        self.assertNotIn("Edit(//**/scripts/**)", negado)
        self.assertIs(True, config["allowManagedPermissionRulesOnly"])
        self.assertEqual(modelo()["env"], config["env"])

    def test_conserto_de_pr_so_tem_os_fluxos_negados(self):
        for valor, fechadas in (("sim", cercar.SO_FLUXOS), ("", cercar.FORA_DO_ALCANCE)):
            with self.subTest(valor):
                regras = cercar.cercar(modelo(), [str(self.raiz)], {"CONSERTO_DE_PR": valor})["permissions"]["deny"]
                negadas = [regra for regra in regras if regra.startswith("Edit")]
                self.assertEqual([f"Edit(//**/{pasta}**)" for pasta in fechadas], negadas)

    def test_so_o_conserto_de_pr_abre_as_pastas(self):
        abertos = [f.name for f in FLUXOS.glob("*.yml") if "CONSERTO_DE_PR" in f.read_text(encoding="utf-8")]
        self.assertEqual(["agent-implement-pr.yml"], abertos)

    def test_link_simbolico_vale_pelo_destino(self):
        (self.raiz / "real").mkdir()
        (self.raiz / "atalho").symlink_to(self.raiz / "real")
        permitido = cercar.cercar(modelo(), [str(self.raiz / "atalho")], {})["permissions"]["allow"]
        self.assertIn(f"Edit(/{self.raiz}/real/**)", permitido)

    def test_terminal_nao_grava_no_que_o_job_usa_depois(self):
        for pasta in (
            "temp/fabrica",
            "temp/_runner_file_commands",
            "ferramentas",
            "trabalho/repo",
            "trabalho/_actions",
        ):
            (self.raiz / pasta).mkdir(parents=True)
        ambiente = {
            "RUNNER_TEMP": str(self.raiz / "temp"),
            "RUNNER_TOOL_CACHE": str(self.raiz / "ferramentas"),
            "RUNNER_WORKSPACE": str(self.raiz / "trabalho/repo"),
            "HOME": str(self.raiz / "casa"),
        }
        with mock.patch.object(cercar, "COPIA", str(self.raiz / "sem-copia")):
            negado = cercar.cercar(modelo(), [], ambiente)["sandbox"]["filesystem"]["denyWrite"]
        esperado = ("temp/_runner_file_commands", "temp/fabrica", "ferramentas", "trabalho/_actions")
        self.assertEqual([str(self.raiz / pasta) for pasta in esperado], negado)

    def test_o_programa_imprime_a_configuracao(self):
        saida = subprocess.check_output(
            [sys.executable, "-I", str(AQUI / "cercar.py"), str(self.raiz)],
            env={"PATH": os.environ["PATH"]},
            text=True,
        )
        config = json.loads(saida)
        self.assertEqual(cercar.cercar(modelo(), [str(self.raiz)], {}), config)

    def test_carregado_com_outro_nome_nao_imprime(self):
        with contextlib.redirect_stdout(io.StringIO()) as saida:
            runpy.run_path(str(AQUI / "cercar.py"), run_name="__ensaio__")
        self.assertEqual("", saida.getvalue())


class CopiaNegada(unittest.TestCase):
    def test_a_copia_dos_scripts_fica_negada_ao_terminal(self):
        self.assertEqual(selar.COPIA, Path(cercar.COPIA))
        pasta = str(Path(self.enterContext(tempfile.TemporaryDirectory())).resolve())
        with mock.patch.object(cercar, "COPIA", pasta):
            self.assertEqual([pasta], cercar.existentes({}))


class SemSaidaDoSandbox(unittest.TestCase):
    def test_o_agente_nao_repete_comando_fora_do_sandbox(self):
        sandbox = cercar.cercar(modelo(), [], {})["sandbox"]
        self.assertIs(False, sandbox["allowUnsandboxedCommands"])


class PastasDoBlindar(unittest.TestCase):
    def blindar(self, *nomes):
        raiz = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        falsos = raiz / "bin"
        falsos.mkdir()
        (falsos / "sudo").write_text('#!/bin/sh\nif [ "$1" = install ]; then cp "$5" "$CAPTURA"; fi\n')
        (falsos / "sudo").chmod(0o755)
        for nome in ("partida", *nomes):
            subprocess.run(["git", "init", "-q", str(raiz / nome)], check=True)
        subprocess.run(
            ["bash", str(AQUI / "blindar.sh"), *(str(raiz / nome) for nome in nomes)],
            cwd=raiz / "partida",
            env={"PATH": f"{falsos}:{os.environ['PATH']}", "CAPTURA": str(raiz / "config.json")},
            check=True,
        )
        config = json.loads((raiz / "config.json").read_text(encoding="utf-8"))
        editaveis = [r for r in config["permissions"]["allow"] if r.startswith("Edit") and r != "Edit(//tmp/**)"]
        return raiz, editaveis

    def test_sem_argumento_vale_a_pasta_atual(self):
        raiz, editaveis = self.blindar()
        self.assertEqual([f"Edit(/{raiz}/partida/**)"], editaveis)

    def test_com_um_argumento_vale_ele(self):
        raiz, editaveis = self.blindar("repo")
        self.assertEqual([f"Edit(/{raiz}/repo/**)"], editaveis)

    def test_com_dois_argumentos_o_primeiro_fica_fora(self):
        raiz, editaveis = self.blindar("repo", "arvore")
        self.assertEqual([f"Edit(/{raiz}/arvore/**)"], editaveis)


class EnsaioDocumentado(unittest.TestCase):
    def setUp(self):
        texto = (AQUI.parents[1] / "docs/agents/ensaio-do-isolamento.md").read_text(encoding="utf-8")
        blocos = [bloco.partition("\n")[2].strip() for bloco in texto.split("\n```")[1::2]]
        self.filtro, _, _, self.comando, self.saida = blocos

    def test_o_comando_mantem_as_pastas_do_job(self):
        raiz = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        pastas = [raiz / nome for nome in ("temp/_runner_file_commands", "ferramentas", "casa/.local")]
        for pasta in pastas:
            pasta.mkdir(parents=True)
        ambiente = {
            "PATH": os.environ["PATH"],
            "RUNNER_TEMP": str(raiz / "temp"),
            "RUNNER_TOOL_CACHE": str(raiz / "ferramentas"),
            "HOME": str(raiz / "casa"),
        }
        roteiro = f"{self.filtro}\n{self.comando}"
        saida = subprocess.check_output(["sh", "-c", roteiro], cwd=AQUI.parents[1], env=ambiente, text=True)
        for pasta in pastas:
            self.assertIn(str(pasta), saida)

    def test_a_saida_e_tudo_o_que_a_fabrica_entrega(self):
        ambiente = {
            "RUNNER_TEMP": "/home/runner/work/_temp",
            "RUNNER_TOOL_CACHE": "/opt/hostedtoolcache",
            "RUNNER_WORKSPACE": "/home/runner/work/home-repo",
            "HOME": "/home/runner",
        }
        with mock.patch.object(os.path, "isdir", lambda pasta: not pasta.endswith("/_temp/fabrica")):
            config = cercar.cercar(modelo(), ["/tmp/ensaio-repo"], ambiente)
        programa = self.filtro.removeprefix("F='").removesuffix("'")
        saida = subprocess.check_output([sys.executable, "-I", "-c", programa], input=json.dumps(config), text=True)
        self.assertEqual(saida.strip(), self.saida)
        for chave, valor in config.items():
            if valor != modelo().get(chave):
                self.assertIn(f'"{chave}"', programa)


class CopiaSelada(unittest.TestCase):
    def test_depois_do_agente_so_roda_a_copia_selada(self):
        for nome in ("etapa", "implement", "implement-pr", "review"):
            with self.subTest(fluxo=nome):
                texto = (FLUXOS / f"agent-{nome}.yml").read_text(encoding="utf-8")
                chave = texto.index("secrets.CLAUDE_CODE_OAUTH_TOKEN")
                self.assertLess(texto.index("scripts/fabrica/selar.py"), chave)
                self.assertNotIn("sudo tar", texto)
                depois = texto[chave:].split("\n  publish:")[0].split("\n  apply:")[0]
                chamadas = [linha for linha in depois.splitlines() if "-m scripts." in linha]
                self.assertTrue(chamadas)
                for linha in chamadas:
                    self.assertIn("PYTHONPATH=/var/lib/fabrica-base python3 -P -m", linha)


if __name__ == "__main__":
    unittest.main()
