import os
import re
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

from scripts.freios.instalar import CHECKS, RAIZ

COMANDO = 'python -m scripts.freios.auditoria_npm --raiz "$GITHUB_WORKSPACE'
PASSO_DA_PR = "npm audit com a auditoria da PR, se ela mudou"
AUDITOR = "scripts/freios/auditoria_npm.py"


def ler(nome):
    return (RAIZ / ".github" / "workflows" / nome).read_text(encoding="utf-8")


def job(texto, nome):
    return re.split(r"(?m)^  (?=\S)", texto.split(f"\n  {nome}:\n")[1])[0]


class AuditoriaUmaVezPorPr(unittest.TestCase):
    def test_o_check_obrigatorio_audita_todo_evento_de_pr_e_nunca_e_pulado(self):
        auditoria = job(ler("freios.yml"), "auditoria")
        self.assertIn("    name: Auditoria de dependências\n", auditoria)
        self.assertIn("Auditoria de dependências", CHECKS)
        self.assertIn(COMANDO + '" --base "$BASE_SHA"', auditoria)
        self.assertNotRegex(auditoria, r"(?m)^    (if|needs):")
        self.assertNotIn("continue-on-error", auditoria)
        passos = [passo for passo in auditoria.split("\n      - ") if COMANDO in passo]
        self.assertEqual(len(passos), 2)
        for passo in passos:
            self.assertNotRegex(passo, r"(?m)^(?: {8})?if:")
            self.assertRegex(passo, r'--base "\$BASE_SHA"\n')
        self.assertRegex(ler("freios.yml"), r"(?m)^  pull_request:\n    types: \[opened, synchronize, reopened, ")

    def test_o_ensaio_nao_repete_a_auditoria_na_pr_e_a_mantem_na_main(self):
        self.assertIn(
            "    uses: ./.github/workflows/fabrica.yml\n    with:\n      auditar: ${{ github.event_name != 'pull_request' }}\n",
            job(ler("ensaio-da-fabrica.yml"), "ensaio"),
        )

    def test_quem_chama_a_fabrica_sem_dizer_nada_continua_auditado(self):
        fabrica = ler("fabrica.yml")
        self.assertIn(
            "  workflow_call:\n    inputs:\n      auditar:\n        type: boolean\n        default: true\n", fabrica
        )
        auditoria = job(fabrica, "auditoria")
        self.assertIn("    if: inputs.auditar\n", auditoria)
        self.assertIn(COMANDO + '/projeto" --base "$BASE_SHA"', auditoria)
        self.assertNotIn("auditar", ler("freios.yml") + job(fabrica, "freios"))


@unittest.skipUnless(os.name == "posix" and shutil.which("bash"), "sem bash")
class AuditorDaPr(unittest.TestCase):
    def rodar(self, da_base, da_pr, saida=0, mudado="auditoria_npm.py"):
        passo = job(ler("freios.yml"), "auditoria").split(f"- name: {PASSO_DA_PR}\n")[1].split("\n      - ")[0]
        script = textwrap.dedent(passo.split("run: |\n")[1].split("        env:\n")[0])
        with tempfile.TemporaryDirectory() as pasta:
            base, ramo, falsos = (Path(pasta) / nome for nome in ("base", "ramo", "bin"))
            for raiz, texto in ((base, da_base), (ramo, da_pr)):
                (raiz / AUDITOR).parent.mkdir(parents=True)
                for nome in ("auditoria_npm.py", "saida_utf8.py", "__init__.py"):
                    (raiz / AUDITOR).with_name(nome).write_text(texto if nome == mudado else "", encoding="utf-8")
            falsos.mkdir()
            (falsos / "python").write_text(
                f'#!/bin/sh\necho "$PWD $*" > "{pasta}/chamada"\nexit {saida}\n', encoding="utf-8"
            )
            (falsos / "python").chmod(0o755)
            ambiente = {
                "PATH": f"{falsos}{os.pathsep}{os.environ['PATH']}",
                "GITHUB_WORKSPACE": str(ramo),
                "FREIOS_RAIZ": str(base),
                "BASE_SHA": "abc",
            }
            feito = subprocess.run(["bash", "-eo", "pipefail", "-c", script], cwd=ramo, env=ambiente, check=False)
            chamada = Path(pasta) / "chamada"
            esperada = f"{ramo.resolve()} -m scripts.freios.auditoria_npm --raiz {ramo} --base abc\n"
            return feito.returncode, chamada.exists() and chamada.read_text(encoding="utf-8") == esperada

    def test_auditor_mudado_pela_pr_tambem_roda_e_barra(self):
        self.assertEqual(self.rodar("velho", "novo"), (0, True))
        self.assertEqual(self.rodar("velho", "novo", saida=1), (1, True))

    def test_modulo_que_o_auditor_importa_mudado_pela_pr_tambem_roda_e_barra(self):
        importados = re.findall(
            r"(?m)^from scripts\.freios import (\w+)$", (RAIZ / AUDITOR).read_text(encoding="utf-8")
        )
        self.assertIn("saida_utf8", importados)
        for nome in ("__init__", *importados):
            with self.subTest(modulo=nome):
                self.assertEqual(self.rodar("velho", "novo", saida=1, mudado=f"{nome}.py"), (1, True))

    def test_auditor_igual_ao_da_base_nao_roda_duas_vezes(self):
        self.assertEqual(self.rodar("igual", "igual", saida=1), (0, False))


if __name__ == "__main__":
    unittest.main()
