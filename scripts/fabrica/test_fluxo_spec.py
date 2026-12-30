import unittest

from scripts.fabrica import entrada, porteiro
from scripts.fabrica.simulador import Simulador
from scripts.fabrica.spec_do_mapa import ETIQUETA, marca, spec_existente
from scripts.fabrica.test_fluxos_dos_agentes import RAIZ, jobs


class FluxoSpec(unittest.TestCase):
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

    def test_reconhece_a_spec_fechada_do_token_do_workflow(self):
        issue = dict(number=19, state="closed", user={"id": 41898282, "login": "github-actions[bot]"}, body=marca(10))
        api = Simulador("dono/projeto", {"issues?state=all&per_page=100&page=1": [issue]})
        self.assertEqual(spec_existente(api, 10), 19)
        self.assertEqual(api.efeitos, [])
