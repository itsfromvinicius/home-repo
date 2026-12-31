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

from scripts.fabrica import cercar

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


class CopiaSelada(unittest.TestCase):
    def test_depois_do_agente_so_roda_a_copia_selada(self):
        for nome in ("etapa", "implement", "implement-pr", "review"):
            with self.subTest(fluxo=nome):
                texto = (FLUXOS / f"agent-{nome}.yml").read_text(encoding="utf-8")
                chave = texto.index("secrets.CLAUDE_CODE_OAUTH_TOKEN")
                self.assertLess(texto.index("sudo tar -x --no-same-owner -C /opt/fabrica-base"), chave)
                depois = texto[chave:].split("\n  publish:")[0].split("\n  apply:")[0]
                chamadas = [linha for linha in depois.splitlines() if "-m scripts." in linha]
                self.assertTrue(chamadas)
                for linha in chamadas:
                    self.assertIn("PYTHONPATH=/opt/fabrica-base python3 -P -m", linha)


if __name__ == "__main__":
    unittest.main()
