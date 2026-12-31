import unittest

from scripts.fabrica.test_fluxos_dos_agentes import RAIZ, jobs


class FluxoDestrava(unittest.TestCase):
    def test_so_roda_ligado_com_codigo_da_principal(self):
        texto, partes = jobs("destrava")
        self.assertEqual(["destravar"], list(partes))
        for trecho in (
            "vars.FABRICA_AGENTES == 'ligada'",
            "vars.FABRICA_REVISAO == 'ligada'",
            "(vars.FABRICA_DESTRAVA == 'ligada' || vars.FABRICA_DESTRAVA == 'comenta')",
            "github.ref_name == github.event.repository.default_branch",
            "ref: ${{ github.event.repository.default_branch }}",
            "persist-credentials: false",
        ):
            self.assertIn(trecho, partes["destravar"])
        for proibido in ("CLAUDE_CODE_OAUTH_TOKEN", "pull_request:", "pull_request_target", "contents: write"):
            self.assertNotIn(proibido, texto)

    def test_quem_chama_o_passo_recebe_a_variavel(self):
        for nome in ("loop", "promote-queued", "destrava"):
            texto = (RAIZ / f".github/workflows/agent-{nome}.yml").read_text(encoding="utf-8")
            self.assertEqual(1, texto.count("FABRICA_DESTRAVA: ${{ vars.FABRICA_DESTRAVA }}"), nome)


if __name__ == "__main__":
    unittest.main()
