import json
import os
import re
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

from scripts.fabrica import porteiro

RAIZ = Path(__file__).resolve().parents[2]
FLUXOS = {"implement": "agent:implement", "review": "agent:review", "explore": "agent:explore"}
LEITURA = "    permissions:\n" + "".join(
    f"      {alvo}: read\n" for alvo in ("contents", "issues", "pull-requests", "actions", "checks")
)


def jobs(nome):
    partes, atual = {}, None
    texto = (RAIZ / f".github/workflows/agent-{nome}.yml").read_text(encoding="utf-8")
    for linha in texto.split("\njobs:\n")[1].split("\n"):
        if linha.startswith("  ") and linha[2:3].strip() and linha.endswith(":"):
            atual = linha.strip()[:-1]
            partes[atual] = ""
        partes[atual] += linha + "\n"
    return texto, partes


def prints_recebidos(nome, prints):
    passo = re.search(r"id: receive\n        run: \|\n((?:          .*\n)+)", jobs(nome)[1]["publish"])[1]
    with tempfile.TemporaryDirectory() as pasta:
        entrega = Path(pasta) / "delivery"
        entrega.mkdir()
        (entrega / "review-verdict.md").write_text("ok", encoding="utf-8")
        for foto in prints:
            (entrega / "evidence").mkdir()
            (entrega / "evidence" / foto).write_bytes(b"x")
        comando = "python3() { :; }\n" + textwrap.dedent(passo).replace("/tmp/", f"{pasta}/")
        subprocess.run(
            ["bash", "-e", "-c", comando],
            check=True,
            capture_output=True,
            env={**os.environ, "HEAD_SHA": "a", "GITHUB_SHA": "a", "GITHUB_OUTPUT": "/dev/null"},
        )
        return [foto.name for foto in (Path(pasta) / "evidence").iterdir()]


class Fluxos(unittest.TestCase):
    def test_o_job_do_agente_so_le_e_so_ele_tem_a_chave_do_claude(self):
        for nome in FLUXOS:
            _, partes = jobs(nome)
            with self.subTest(nome=nome):
                self.assertNotIn("FACTORY_PAT", partes[nome])
                self.assertNotRegex(partes[nome], r"GH_TOKEN: (?!\$\{\{ github\.token \}\}\n)")
                self.assertIn("    permissions:\n      contents: read\n", partes[nome])
                self.assertEqual(
                    [nome], [parte for parte, texto in partes.items() if "secrets.CLAUDE_CODE_OAUTH_TOKEN" in texto]
                )

    def test_nada_roda_desligado_nem_antes_do_porteiro(self):
        for nome, rotulo in FLUXOS.items():
            _, partes = jobs(nome)
            with self.subTest(nome=nome):
                self.assertIn(
                    f"    if: vars.FABRICA_AGENTES == 'ligada' && github.event.label.name == '{rotulo}'\n",
                    partes["liberar"],
                )
                self.assertLess(partes["liberar"].index("entrada liberar"), partes["liberar"].index("FACTORY_PAT"))
                self.assertRegex(
                    partes[nome],
                    r"\n    if: github\.run_attempt == 1 && needs\.liberar\.outputs\.liberado( && [^|\n]+)?\n",
                )

    def test_a_entrega_chega_com_print_e_sem_print(self):
        for nome in ("implement", "review"):
            for prints in ([], ["tela.png"]):
                with self.subTest(nome=nome, prints=prints):
                    self.assertEqual(prints, prints_recebidos(nome, prints))

    def test_nada_mescla_nem_forca(self):
        for nome in FLUXOS:
            self.assertNotRegex(jobs(nome)[0], r"gh pr merge|/merge|--force|--auto|HEAD:refs|write-all|: write")

    def test_so_o_job_do_agente_abre_o_codigo_da_pr(self):
        texto, partes = jobs("review")
        self.assertIn("  pull_request:\n    types: [labeled]\n", texto)
        self.assertNotIn("pull_request_target", texto)
        principal = "        with:\n          ref: ${{ github.event.repository.default_branch }}\n"
        for nome, parte in partes.items():
            abertos = [pedaco.split("\n", 1)[1] for pedaco in parte.split("actions/checkout@")[1:]]
            fora = [aberto for aberto in abertos if not aberto.startswith(principal)]
            self.assertEqual(1 if nome == "review" else 0, len(fora), nome)

    def test_o_que_roda_da_pr_junto_da_chave_tem_revisao_manual(self):
        parte = jobs("review")[1]["review"]
        ate_a_chave = parte[: parte.index("- name: Pack")]
        lidos = re.findall(r"(?:-r|--prefix|config core\.hooksPath|run: bash|bin/tsx) (\.?[\w-]+[\w./-]*)", ate_a_chave)
        esperados = {
            ".githooks",
            ".sandcastle",
            "scripts/freios",
            "scripts/freios/requirements.txt",
            "scripts/video/requirements-montar.txt",
            "scripts/fabrica/blindar.sh",
            ".sandcastle/agent-workflows/review/review.ts",
        }
        self.assertEqual(esperados, set(lidos))
        self.assertNotIn("python -m", ate_a_chave)
        for caminho in [
            *esperados,
            ".npmrc",
            "tsconfig.json",
            "node_modules",
            "agent-browser.json",
            ".claude",
            ".mcp.json",
            ".github",
        ]:
            arquivo = caminho if "." in caminho[1:] or caminho == ".npmrc" else f"{caminho}/x"
            with self.subTest(arquivo=arquivo):
                self.assertIsNotNone(porteiro.dos_arquivos([{"filename": arquivo}]))
        self.assertIsNone(porteiro.dos_arquivos([{"filename": "scripts/video/montar.py"}]))

    def test_a_suite_inteira_fica_no_ci_e_cada_papel_tem_seu_modelo(self):
        pasta = RAIZ / ".sandcastle/agent-workflows"
        comum = (pasta / "shared/common.ts").read_text(encoding="utf-8")
        for papel, modelo in {"implement": "claude-sonnet-5-6", "review": "claude-opus-5-6"}.items():
            with self.subTest(papel=papel):
                pedido = (pasta / papel / "prompt.md").read_text(encoding="utf-8")
                self.assertEqual([" --sem-testes"], re.findall(r"freios\.py --tudo( --sem-testes)?", pedido))
                self.assertIn("Never run the whole suite here", pedido)
                self.assertIn(f'claudeAgent("{papel}")', (pasta / papel / f"{papel}.ts").read_text(encoding="utf-8"))
                self.assertIn(f'{papel}: "{modelo}"', comum)

    def test_o_agente_le_o_github_e_nao_escreve(self):
        for nome in ("implement", "review"):
            with self.subTest(nome=nome):
                pedido = (RAIZ / f".sandcastle/agent-workflows/{nome}/prompt.md").read_text(encoding="utf-8")
                self.assertIn("a token that only reads", pedido)
                self.assertIn(LEITURA, jobs(nome)[1][nome])
                self.assertEqual(1, jobs(nome)[1][nome].count("GH_TOKEN: ${{ github.token }}"))

    def test_o_conserto_do_revisor_e_conferido_antes_do_push(self):
        publica = jobs("review")[1]["publish"]
        self.assertLess(publica.index("revisar commits-do-revisor"), publica.index("FACTORY_PAT"))

    def test_a_limpeza_da_chave_esta_na_configuracao_gerenciada(self):
        gerenciado = json.loads((RAIZ / "scripts/fabrica/claude-gerenciado.json").read_text(encoding="utf-8"))
        self.assertEqual("1", gerenciado["env"]["CLAUDE_CODE_SUBPROCESS_ENV_SCRUB"])
        for nome in FLUXOS:
            parte = jobs(nome)[1][nome]
            self.assertLess(parte.index("blindar.sh"), parte.index("secrets.CLAUDE_CODE_OAUTH_TOKEN"))


if __name__ == "__main__":
    unittest.main()
