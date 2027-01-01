import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
FLUXOS = RAIZ / ".sandcastle/agent-workflows"


class EscritaEmScripts(unittest.TestCase):
    def test_quem_corrige_recebe_o_mesmo_texto(self):
        for fluxo in ("implement", "implement-pr", "review"):
            with self.subTest(fluxo):
                self.assertEqual(
                    1, (FLUXOS / fluxo / "prompt.md").read_text(encoding="utf-8").count("{{SCRIPTS_NOTE}}")
                )
                codigo = (FLUXOS / fluxo / f"{fluxo}.ts").read_text(encoding="utf-8")
                self.assertIn("SCRIPTS_NOTE: scriptsNote(", codigo)

    def test_o_texto_ensina_a_gravar_sem_contornar_regra(self):
        codigo = (FLUXOS / "shared/common.ts").read_text(encoding="utf-8")
        for trecho in (
            "Edit and Write tools",
            "`git rm --cached`",
            "the workflow",
            "${forbiddenFolders()}",
            "`.claude/`",
        ):
            self.assertIn(trecho, codigo)
        self.assertIn("pastas_vedadas.json", codigo)

    def test_implementador_da_pr_so_tem_os_fluxos_fechados(self):
        prompt = (FLUXOS / "implement-pr/prompt.md").read_text(encoding="utf-8")
        codigo = (FLUXOS / "implement-pr/implement-pr.ts").read_text(encoding="utf-8")
        self.assertIn('scriptsNote("`.github/workflows/`, `.github/actions/`")', codigo)
        self.assertIn("Only `.github/workflows/` and `.github/actions/` stay untouched", prompt)
        self.assertIn("- Trava: aperta: ", prompt)

    def test_revisor_nao_recebe_ordem_de_mexer_nas_excecoes(self):
        prompt = (FLUXOS / "review/prompt.md").read_text(encoding="utf-8")
        self.assertNotIn("exemption list", prompt)


if __name__ == "__main__":
    unittest.main()
