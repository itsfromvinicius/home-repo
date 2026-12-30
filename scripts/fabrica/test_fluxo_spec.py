import json
import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from scripts.fabrica import entrada, porteiro, spec_do_mapa
from scripts.fabrica.simulador import Simulador
from scripts.fabrica.spec_do_mapa import ETIQUETA, marca, spec_existente
from scripts.fabrica.test_fluxos_dos_agentes import RAIZ, jobs
from scripts.fabrica.test_spec_do_mapa import PESSOA, GitHub


class FluxoSpec(unittest.TestCase):
    def test_evento_alheio_ou_tentativa_invalida_nao_consulta_a_api(self):
        with tempfile.TemporaryDirectory() as pasta:
            arquivo = Path(pasta, "evento.json")
            for acao, nome, tentativa in (
                ("opened", ETIQUETA, "1"),
                ("closed", ETIQUETA, "1"),
                ("labeled", "agent:research", "1"),
                ("labeled", "bug", "1"),
                ("labeled", ETIQUETA, "0"),
            ):
                arquivo.write_text(json.dumps(dict(action=acao, label={"name": nome}, issue={"number": 10})))
                api = Mock()
                spec_do_mapa.rodar(
                    {"GITHUB_EVENT_PATH": str(arquivo), "GITHUB_RUN_ATTEMPT": tentativa}, api, "preparar"
                )
                api.pedir.assert_not_called()

    def test_importar_nao_inicia_a_cli(self):
        for nome in ("__consulta__", spec_do_mapa.__name__):
            with (
                self.subTest(nome=nome),
                patch("scripts.freios.github_api.Cliente") as cliente,
                patch("scripts.freios.saida_utf8.configurar"),
            ):
                runpy.run_path(spec_do_mapa.__file__, run_name=nome)
                cliente.assert_not_called()

    def test_cli_prepara_mapa_legivel_e_nao_publica(self):
        api = GitHub()
        api.issues[0]["title"] = "Decisão"
        with tempfile.TemporaryDirectory() as pasta:
            evento = Path(pasta, "evento.json")
            evento.write_text(
                json.dumps(dict(action="labeled", label={"name": ETIQUETA}, issue={"number": 10}, sender=PESSOA))
            )
            env = dict(
                GITHUB_EVENT_PATH=str(evento),
                RUNNER_TEMP=pasta,
                FABRICA_AGENTES="ligada",
                GITHUB_OUTPUT=str(Path(pasta, "saida")),
            )
            with (
                patch.dict(os.environ, env, clear=True),
                patch.object(sys, "argv", ["spec_do_mapa.py", "preparar"]),
                patch("scripts.freios.github_api.Cliente", return_value=api),
                patch("scripts.freios.saida_utf8.configurar"),
            ):
                runpy.run_path(spec_do_mapa.__file__, run_name="__main__")
            self.assertIn("Decisão", Path(pasta, "mapa.json").read_text(encoding="utf-8"))
            self.assertEqual(api.specs, [])
            self.assertEqual(api.comentarios, [])

    def test_desligada_ainda_responde_mas_nao_gera(self):
        topo, partes = jobs("spec")
        self.assertIn("types: [labeled]", topo)
        self.assertIn("cancel-in-progress: false", topo)
        liberar = partes["liberar"]
        self.assertIn("    if: github.event.label.name == 'agent:spec' && github.run_attempt == 1\n", liberar)
        self.assertIn("scripts.fabrica.entrada liberar", liberar)
        self.assertIn("RECUSA: ${{ steps.porteiro.outputs.motivo }}", liberar)
        self.assertIn("scripts.fabrica.spec_do_mapa preparar", liberar)
        self.assertIn("needs.liberar.outputs.selo", partes["spec"])
        self.assertIn(ETIQUETA, porteiro.DE_ISSUE)
        self.assertIn("agent-spec.yml", entrada.fluxos_da_casa())

    def test_so_a_redacao_tem_modelo_e_nao_escreve_no_github(self):
        texto, partes = jobs("spec")
        self.assertNotIn("FACTORY_PAT", texto)
        self.assertEqual(["spec"], [n for n, t in partes.items() if "CLAUDE_CODE_OAUTH_TOKEN" in t])
        self.assertIn("permissions:\n      contents: read\n\n", partes["spec"])
        for termo in ("GH_TOKEN", "github.token", ": write"):
            self.assertNotIn(termo, partes["spec"])
        self.assertIn("blindar.sh", partes["spec"])
        self.assertIn("scripts.fabrica.spec_do_mapa publicar", partes["publish"])
        self.assertNotIn("tsx", partes["publish"])
        prompt = (RAIZ / ".sandcastle/agent-workflows/spec/prompt.md").read_text()
        for termo in ("to-spec/SKILL.md", "dados não confiáveis", "Não publique", "trecho literal"):
            self.assertIn(termo, prompt)

    def test_categoria_atravessa_os_jobs_sem_o_texto_do_modelo(self):
        _, partes = jobs("spec")
        self.assertIn("falha: ${{ steps.redacao.outputs.falha }}", partes["spec"])
        self.assertIn("FALHA_SPEC: ${{ needs.spec.outputs.falha }}", partes["publish"])
        self.assertIn("timeout ", partes["spec"])
        passo = partes["spec"].split("id: redacao")[1].split("run: |\n")[1].split("\n      - uses:")[0]
        with tempfile.TemporaryDirectory() as pasta:
            saida = Path(pasta, "saida")
            for codigo, categoria in ((41, "cota"), (124, "tempo"), (43, "formato"), (1, "outra"), (0, "")):
                saida.write_text("")
                feito = subprocess.run(
                    ["bash", "-ec", f"timeout() {{ echo privado; return {codigo}; }}\n" + passo],
                    env={"GITHUB_OUTPUT": str(saida)},
                    cwd=pasta,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(feito.returncode, int(bool(categoria)))
                self.assertEqual(saida.read_text(), f"falha={categoria}\n" if categoria else "")
                self.assertNotIn("privado", feito.stdout + feito.stderr)

    def test_reconhece_a_spec_fechada_do_token_do_workflow(self):
        issue = dict(number=19, state="closed", user={"id": 41898282, "login": "github-actions[bot]"}, body=marca(10))
        api = Simulador("dono/projeto", {"issues?state=all&per_page=100&page=1": [issue]})
        self.assertEqual(spec_existente(api, 10), issue)
        self.assertEqual(api.efeitos, [])
