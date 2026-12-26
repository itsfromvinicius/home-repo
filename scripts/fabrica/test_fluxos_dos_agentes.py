import json
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
FLUXOS = {"implement": "agent:implement", "review": "agent:review", "explore": "agent:explore"}


def jobs(nome):
    partes, atual = {}, None
    texto = (RAIZ / f".github/workflows/agent-{nome}.yml").read_text(encoding="utf-8")
    for linha in texto.split("\njobs:\n")[1].split("\n"):
        if linha.startswith("  ") and linha[2:3].strip() and linha.endswith(":"):
            atual = linha.strip()[:-1]
            partes[atual] = ""
        partes[atual] += linha + "\n"
    return texto, partes


class Fluxos(unittest.TestCase):
    def test_o_job_do_agente_so_le_e_so_ele_tem_a_chave_do_claude(self):
        for nome in FLUXOS:
            _, partes = jobs(nome)
            with self.subTest(nome=nome):
                self.assertNotIn("FACTORY_PAT", partes[nome])
                self.assertNotIn("GH_TOKEN", partes[nome])
                self.assertIn("    permissions:\n      contents: read\n\n", partes[nome])
                self.assertEqual([nome], [parte for parte, texto in partes.items() if "secrets.CLAUDE_CODE_OAUTH_TOKEN" in texto])
                self.assertNotIn(" cache", partes[nome])

    def test_nada_roda_desligado_nem_antes_do_porteiro(self):
        for nome, rotulo in FLUXOS.items():
            _, partes = jobs(nome)
            with self.subTest(nome=nome):
                self.assertIn(f"    if: vars.FABRICA_AGENTES == 'ligada' && github.event.label.name == '{rotulo}'\n", partes["liberar"])
                self.assertLess(partes["liberar"].index("entrada liberar"), partes["liberar"].index("FACTORY_PAT"))
                self.assertIn("if: needs.liberar.outputs.liberado", partes[nome])

    def test_nada_mescla_nem_forca(self):
        for nome in FLUXOS:
            self.assertNotRegex(jobs(nome)[0], r"gh pr merge|/merge|--force|--auto|HEAD:refs|write-all|: write")

    def test_o_revisor_segue_as_regras_da_principal(self):
        texto, partes = jobs("review")
        self.assertIn("  pull_request:\n    types: [labeled]\n", texto)
        self.assertNotIn("pull_request_target", texto)
        principal = "        with:\n          ref: ${{ github.event.repository.default_branch }}\n"
        for nome, parte in partes.items():
            abertos = [pedaco.split("\n", 1)[1] for pedaco in parte.split("actions/checkout@")[1:]]
            fora = [aberto for aberto in abertos if not aberto.startswith(principal)]
            self.assertEqual(1 if nome == "review" else 0, len(fora), nome)
        self.assertLess(partes["review"].index("$RUNNER_TEMP/factory"), partes["review"].index("pull_request.head.sha }}\n          fetch-depth"))
        self.assertNotIn("run: .sandcastle", partes["review"])

    def test_a_limpeza_da_chave_esta_na_configuracao_gerenciada(self):
        gerenciado = json.loads((RAIZ / "scripts/fabrica/claude-gerenciado.json").read_text(encoding="utf-8"))
        self.assertEqual("1", gerenciado["env"]["CLAUDE_CODE_SUBPROCESS_ENV_SCRUB"])
        for nome in FLUXOS:
            parte = jobs(nome)[1][nome]
            self.assertLess(parte.index("blindar.sh"), parte.index("secrets.CLAUDE_CODE_OAUTH_TOKEN"))


if __name__ == "__main__":
    unittest.main()
