import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


class MesaSoComDonoTest(unittest.TestCase):
    def test_a_regra_da_mesa_vale_so_na_conversa_com_o_dono(self):
        texto = (RAIZ / "AGENTS.md").read_text(encoding="utf-8")
        regras = [linha for linha in texto.splitlines() if "crew.py mesa" in linha]
        self.assertEqual(len(regras), 1)
        self.assertIn("conversa com o dono", regras[0])
        self.assertIn("não em robô da Fábrica nem worker", regras[0])

    def test_nenhum_prompt_dos_robos_pede_a_mesa(self):
        pasta = RAIZ / ".sandcastle"
        fontes = [*pasta.rglob("*.md"), *pasta.rglob("*.ts")]
        prompts = [p for p in fontes if "node_modules" not in p.parts]
        self.assertIn(pasta / "update-branch" / "prompt.md", prompts)
        self.assertIn(pasta / "agent-workflows" / "spec" / "prompt.ts", prompts)
        pedem = [str(p.relative_to(RAIZ)) for p in prompts if "crew.py mesa" in p.read_text(encoding="utf-8")]
        self.assertEqual(pedem, [])


if __name__ == "__main__":
    unittest.main()
