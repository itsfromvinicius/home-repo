import re
import unittest

from scripts.fabrica.test_fluxos_dos_agentes import FLUXOS, RAIZ, jobs


class FluxoDestrava(unittest.TestCase):
    def test_so_o_job_final_ganha_escrita_e_uma_so(self):
        escritas = {"implement": "issues", "review": "pull-requests", "implement-pr": "pull-requests"}
        for nome in FLUXOS:
            texto, partes = jobs(nome)
            esperado = [escritas[nome]] if nome in escritas else []
            self.assertEqual(esperado, re.findall(r"([a-z-]+): write", texto), nome)
            if esperado:
                self.assertIn(f"{esperado[0]}: write", partes["finish"])

    def test_so_roda_ligado_com_codigo_da_principal(self):
        texto, partes = jobs("destrava")
        self.assertEqual(["destravar", "diagnosticar", "aplicar"], list(partes))
        for trecho in (
            "vars.FABRICA_AGENTES == 'ligada'",
            "vars.FABRICA_REVISAO == 'ligada'",
            "vars.FABRICA_DESTRAVA == 'ligada'",
            "github.ref_name == github.event.repository.default_branch",
            "ref: ${{ github.event.repository.default_branch }}",
            "persist-credentials: false",
        ):
            self.assertIn(trecho, partes["destravar"])
        for proibido in ("pull_request:", "pull_request_target", "contents: write"):
            self.assertNotIn(proibido, texto)

    def test_a_chave_do_modelo_fica_num_job_que_nao_escreve(self):
        _, partes = jobs("destrava")
        com_modelo = partes["diagnosticar"]
        self.assertEqual(["diagnosticar"], [n for n, t in partes.items() if "CLAUDE_CODE_OAUTH_TOKEN" in t])
        self.assertEqual(["secrets.CLAUDE_CODE_OAUTH_TOKEN"], re.findall(r"secrets\.\w+", com_modelo))
        self.assertIn("    permissions:\n      contents: read\n    steps:", com_modelo)
        self.assertNotIn("github.token", com_modelo)
        self.assertLess(com_modelo.index("blindar.sh"), com_modelo.index("CLAUDE_CODE_OAUTH_TOKEN"))
        for nome, parte in partes.items():
            self.assertIn("ref: ${{ github.event.repository.default_branch }}", parte, nome)
            self.assertIn("persist-credentials: false", parte, nome)

    def test_a_prova_e_conferida_sem_chave_antes_de_aplicar(self):
        passos = jobs("destrava")[1]["aplicar"].split("      - name: ")
        (prova,) = [p for p in passos if "laudo conferir" in p]
        self.assertNotRegex(prova, r"secrets\.|github\.token")
        self.assertIn("laudo aplicar", passos[-1])

    def test_a_instrucao_chega_ao_proximo_agente(self):
        self.assertIn("scripts.fabrica.laudo anexar", jobs("implement")[1]["liberar"])
        feito = jobs("implement-pr")[1]["liberar"]
        self.assertLess(feito.index("retorno conserto"), feito.index("laudo anexar"))

    def test_quem_chama_o_passo_recebe_a_variavel(self):
        for nome in ("loop", "promote-queued", "destrava"):
            texto = (RAIZ / f".github/workflows/agent-{nome}.yml").read_text(encoding="utf-8")
            self.assertEqual(1, texto.count("FABRICA_DESTRAVA: ${{ vars.FABRICA_DESTRAVA }}"), nome)


if __name__ == "__main__":
    unittest.main()
