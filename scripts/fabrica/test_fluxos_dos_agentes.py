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
FLUXOS = {
    "implement": "agent:implement",
    "review": "agent:review",
    "explore": "agent:explore",
    "implement-pr": "agent:implement",
}
DE_PR = ("review", "implement-pr")
CHAVE = {"implement-pr": " && vars.FABRICA_REVISAO == 'ligada'"}


def jobs(nome):
    partes, atual = {}, None
    if nome == "explore":
        nome = "etapa"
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
            env={**os.environ, "HEAD_SHA": "a", "GITHUB_SHA": "a", "GITHUB_OUTPUT": "/dev/null", "PROTEGIDA": "nao"},
        )
        return [foto.name for foto in (Path(pasta) / "evidence").iterdir()]


class Fluxos(unittest.TestCase):
    def test_cada_agente_pede_o_papel_do_seu_modelo(self):
        for nome in (*FLUXOS, "update-branch"):
            with self.subTest(nome=nome):
                pasta = ".sandcastle" if nome == "update-branch" else ".sandcastle/agent-workflows"
                codigo = (RAIZ / pasta / nome / f"{nome}.ts").read_text(encoding="utf-8")
                papel = "analysis" if nome in ("review", "explore") else "implementation"
                origem = "const agent =" if nome == "implement" else "agent:"
                self.assertEqual([f'"{papel}"'], re.findall(rf"{origem}\s*claudeAgent\(([^)]*)\)", codigo))

    def test_prompts_deixam_a_suite_inteira_para_o_ci(self):
        for nome in ("implement", *DE_PR):
            with self.subTest(nome=nome):
                prompt = (RAIZ / f".sandcastle/agent-workflows/{nome}/prompt.md").read_text(encoding="utf-8")
                comandos = re.findall(r"freios\.py --tudo[^`\n]*", prompt)
                origem = "refs/remotes/origin" if nome == "review" else "origin"
                self.assertEqual(comandos, ["freios.py --tudo --sem-testes --base " + origem + "/{{BASE_REF}}"])
                self.assertIn("unittest <affected modules>", prompt)
                self.assertNotIn("unittest discover", prompt)

    def test_a_revisao_exige_prova_no_diff_final_sem_pular_caso_obrigatorio(self):
        prompt = (RAIZ / ".sandcastle/agent-workflows/review/prompt.md").read_text(encoding="utf-8")
        contrato = " ".join(prompt.split())
        for exigencia in (
            "Prove the final diff",
            "every hunk you added as reviewer",
            "compare the affected output before and after",
            "both sides of changed limits (including the boundary)",
            "one mutant per changed invariant",
            "a skip, even in a green run, is missing proof",
            "final commit, commands, results, mutants, and any missing proof",
            "Do not mark missing proof as passed",
            "same affected checks must pass in CI on the version that will enter",
        ):
            with self.subTest(exigencia=exigencia):
                self.assertIn(exigencia, contrato)

    def test_actions_write_fica_so_nos_fluxos_e_jobs_confiaveis(self):
        workflows = RAIZ / ".github/workflows"
        confiaveis = {
            "reexecutar-registro-da-pr.yml",
            "agent-promote-behind.yml",
            "agent-update-branch.yml",
        }
        com_escrita = {
            caminho.name
            for caminho in workflows.glob("*.yml")
            if re.search(
                r"(?m)^\s*(?:actions:\s*write|permissions:\s*write-all)\s*$", caminho.read_text(encoding="utf-8")
            )
        }
        self.assertEqual(com_escrita, confiaveis)
        texto, partes = jobs("update-branch")
        self.assertIn("permissions: {}", texto.split("\njobs:")[0])
        self.assertNotIn("pull_request_target", texto)
        self.assertIn("github.ref == 'refs/heads/main'", partes["liberar"])
        self.assertNotIn("actions: write", partes["update-branch"])
        self.assertNotIn("FACTORY_PAT", partes["update-branch"])
        self.assertEqual(partes["publish"].count("actions/checkout@"), 1)
        self.assertIn("ref: ${{ github.sha }}", partes["publish"])
        for fluxo in ("loop", "promote-behind"):
            with self.subTest(fluxo=fluxo):
                fonte, _ = jobs(fluxo)
                self.assertEqual(fonte.count("actions/checkout@"), 1)
                self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", fonte)
                self.assertNotIn("ref: ${{ github.event.pull_request.head", fonte)
        reexecutar = (workflows / "reexecutar-registro-da-pr.yml").read_text(encoding="utf-8")
        self.assertIn("  issue_comment:", reexecutar)
        self.assertEqual(reexecutar.count("actions/checkout@"), 1)
        self.assertNotIn("ref:", reexecutar)

    def test_atualizador_pede_revisao_com_credencial_so_depois_do_push_e_da_limpeza(self):
        _, partes = jobs("update-branch")
        publicador = partes["publish"]
        antes, revisao_e_aviso = publicador.split("      - name: Request review of the new head")
        revisao, aviso = revisao_e_aviso.split("      - name: Report failure to request review")
        self.assertIn("id: review-request", revisao)
        self.assertIn("steps.review-request.outcome == 'failure'", aviso)
        self.assertIn("GH_TOKEN: ${{ secrets.FACTORY_PAT }}", aviso)
        self.assertNotIn("--remove-label 'agent:blocked'", publicador)
        self.assertIn("NOVO: ${{ steps.verify.outputs.novo }}", aviso)
        self.assertIn("atualiza_pr avisar-falha-da-revisao", aviso)
        self.assertNotIn("--remove-label 'agent:in-progress'", antes)
        self.assertNotRegex(publicador, r"--remove-label\s+['\"]?needs-a-human\b")
        self.assertIn("steps.push.outputs.enviado", revisao)
        self.assertIn("GH_TOKEN: ${{ secrets.FACTORY_PAT }}", revisao)
        self.assertIn("NOVO: ${{ steps.verify.outputs.novo }}", revisao)
        self.assertIn("scripts.fabrica.atualiza_pr revisar", revisao)

    def test_o_job_do_agente_so_le_e_so_ele_tem_a_chave_do_claude(self):
        for nome in FLUXOS:
            _, partes = jobs(nome)
            with self.subTest(nome=nome):
                self.assertNotIn("FACTORY_PAT", partes[nome])
                self.assertNotIn("GH_TOKEN", partes[nome])
                self.assertIn("    permissions:\n      contents: read\n\n", partes[nome])
                self.assertEqual(
                    [nome], [parte for parte, texto in partes.items() if "secrets.CLAUDE_CODE_OAUTH_TOKEN" in texto]
                )

    def test_nada_roda_desligado_nem_antes_do_porteiro(self):
        for nome, rotulo in FLUXOS.items():
            _, partes = jobs(nome)
            with self.subTest(nome=nome):
                self.assertIn(
                    f"    if: vars.FABRICA_AGENTES == 'ligada'{CHAVE.get(nome, '')} && github.event.label.name == '{rotulo}'\n"
                    if nome != "explore"
                    else "    if: vars.FABRICA_AGENTES == 'ligada' && github.event_name == 'issues' && (github.event.label.name == 'agent:explore' || github.event.label.name == 'agent:research')\n",
                    partes["liberar"],
                )
                self.assertLess(partes["liberar"].index("entrada liberar"), partes["liberar"].index("FACTORY_PAT"))
                self.assertIn("          FABRICA_FILA: ${{ vars.FABRICA_FILA }}", partes["liberar"])
                self.assertRegex(
                    partes[nome],
                    r"\n    if: github\.run_attempt == 1 && needs\.liberar\.outputs\.liberado( && [^|\n]+)?\n",
                )

    def test_admissao_e_promocao_usam_a_mesma_trava_so_no_job_de_decisao(self):
        _, implementar = jobs("implement")
        promotor, partes = jobs("promote-queued")
        self.assertIn("vars.FABRICA_FILA == 'ligada' && 'fabrica-fila-issues'", implementar["liberar"])
        self.assertNotIn("fabrica-fila-issues", implementar["implement"])
        self.assertIn("      group: fabrica-fila-issues", partes["promote"])
        self.assertIn("vars.FABRICA_FILA == 'ligada'", partes["promote"])
        self.assertIn("steps.vaga.outputs.liberado", implementar["liberar"])
        revisao = "          FABRICA_REVISAO: ${{ vars.FABRICA_REVISAO }}"
        self.assertIn(
            revisao, implementar["liberar"].split("      - name: Admit the ticket or put it in the queue\n")[1]
        )
        self.assertIn(revisao, partes["promote"])
        self.assertIn("          FILA_PAT: ${{ secrets.FACTORY_PAT }}", partes["promote"])
        self.assertIn("  schedule:\n", promotor)
        self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", promotor)
        self.assertNotIn("pull_request_target", promotor)

    def test_sem_interruptor_o_gate_preserva_o_caminho_anterior(self):
        _, partes = jobs("implement")
        bloco = partes["liberar"].split("      - name: Admit the ticket or put it in the queue\n")[1]
        shell = textwrap.dedent(bloco.split("        run: |\n")[1].split("\n      - name:")[0])
        esperado = {"": "liberado=sim\n", "desligada": "liberado=sim\n", "ligada": "-m scripts.fabrica.fila admitir\n"}
        with tempfile.TemporaryDirectory() as pasta:
            for chave, resultado in esperado.items():
                with self.subTest(chave=chave):
                    saida = Path(pasta) / (chave or "ausente")
                    subprocess.run(
                        ["bash", "-e", "-c", 'python3() { echo "$*" >> "$GITHUB_OUTPUT"; }\n' + shell],
                        env={**os.environ, "FABRICA_FILA": chave, "GITHUB_OUTPUT": str(saida)},
                        check=True,
                    )
                    self.assertEqual(resultado, saida.read_text())

    def test_a_entrega_chega_com_print_e_sem_print(self):
        for nome in ("implement", "review"):
            for prints in ([], ["tela.png"]):
                with self.subTest(nome=nome, prints=prints):
                    self.assertEqual(prints, prints_recebidos(nome, prints))

    def test_nada_mescla_nem_forca(self):
        for nome in FLUXOS:
            self.assertNotRegex(jobs(nome)[0], r"gh pr merge|/merge|--force|--auto|HEAD:refs|write-all|: write")

    def test_observador_nao_publica_nem_decide_a_entrega(self):
        _, partes = jobs("implement-pr")
        self.assertIn("conferir", partes)
        job = partes["conferir"]
        self.assertIn("needs: publish", job)
        self.assertIn("continue-on-error: true", job)
        self.assertIn("contents: read", job)
        self.assertIn("pull-requests: read", job)
        self.assertIn("needs: [publish, conferir]", partes["relatar"])
        self.assertNotIn("secrets", partes["relatar"])
        self.assertNotIn("GH_TOKEN", job.split("id: medir")[1])
        self.assertNotRegex(job, r"secrets|: write|FACTORY_PAT|git push|gh pr")
        self.assertIn("python3 -m scripts.fabrica.observador", job)
        self.assertNotIn("conferir", partes["publish"] + partes["finish"])

    def test_so_o_job_do_agente_abre_o_codigo_da_pr(self):
        principal = "        with:\n          ref: ${{ github.event.repository.default_branch }}\n"
        for fluxo in DE_PR:
            texto, partes = jobs(fluxo)
            self.assertIn("  pull_request:\n    types: [labeled]\n", texto)
            self.assertNotIn("pull_request_target", texto)
            for nome, parte in partes.items():
                abertos = [pedaco.split("\n", 1)[1] for pedaco in parte.split("actions/checkout@")[1:]]
                fora = [aberto for aberto in abertos if not aberto.startswith(principal)]
                self.assertEqual(1 if nome == fluxo == "implement-pr" else 0, len(fora), nome)

    def test_revisao_e_conserto_da_mesma_pr_nao_correm_juntos(self):
        for fluxo in DE_PR:
            self.assertIn("format('agent-mutate-pr-{0}', github.event.pull_request.number)", jobs(fluxo)[0])

    def test_o_registro_sai_do_job_confiavel_e_so_com_a_chave_da_revisao(self):
        _, partes = jobs("review")
        self.assertNotIn("registro_do_revisor", partes["review"])
        passo = partes["publish"].split("- name: Write the review record\n")[1]
        self.assertIn("        if: vars.FABRICA_REVISAO == 'ligada' && steps.push.outputs.fallback != 'true'\n", passo)
        self.assertIn(
            "python3 -m scripts.fabrica.reserva_pr vigiar\n          python3 -m scripts.fabrica.registro_do_revisor\n",
            passo,
        )

    def test_explore_nao_limpa_o_trabalho_do_implementador(self):
        fim = jobs("explore")[1]["finish"]
        self.assertIn("needs.apply.result != 'success'", fim)
        self.assertNotIn("Always remove in-progress", fim)
        self.assertIn("ignore-", jobs("implement")[0].split("jobs:")[0])
        self.assertIn("Implementar issue #{0}", jobs("implement")[0])

    def test_recusa_tira_o_pedido_e_explicita_quem_decide(self):
        for nome in DE_PR:
            gate = jobs(nome)[1]["liberar"]
            parada = gate.split("Transition labels")[1].split("Collect the ticket")[0]
            self.assertNotIn("vars.FABRICA_REVISAO", parada)
            self.assertNotIn("needs-a-human", jobs(nome)[0])
            self.assertIn("MOTIVO: ${{ steps.liberar.outputs.motivo }}", parada)
            self.assertNotIn("gh pr comment", parada + jobs(nome)[1]["finish"])
            self.assertIn("python3 -m scripts.fabrica.reserva_pr", parada)
            self.assertNotIn("scripts.fabrica.estado pr", gate)
            self.assertIn("github.run_attempt == 1", parada)

    def test_a_pr_nasce_com_as_linhas_do_registro(self):
        publicar = jobs("implement")[1]["publish"]
        self.assertLess(publicar.index('entrega completar "$body_file"'), publicar.index("gh pr create"))

    def test_pr_pronta_e_sem_etiqueta_incondicional(self):
        publicar = jobs("implement")[1]["publish"]
        self.assertNotIn("--draft", publicar)
        self.assertNotIn('--add-label "agent:review"', publicar)
        self.assertNotIn("python3 -m scripts.fabrica.passo", publicar)

    def test_revisao_so_entrega_arvore_limpa(self):
        trecho = jobs("review")[1]["review"].split("git status --porcelain")[1].split("fi\n")[0]
        self.assertIn("exit 1", trecho)

    def test_o_ramo_nao_decide_a_entrada(self):
        for nome in (*DE_PR, "loop"):
            self.assertNotIn("agent/issue-", jobs(nome)[0])
        for nome in DE_PR:
            self.assertNotIn("agent:loop", jobs(nome)[1]["liberar"])
        self.assertIn("steps.liberar.outputs.limpo", jobs("review")[1]["liberar"])

    def test_nenhum_fluxo_usa_o_evento_que_o_github_barra_em_repo_publico(self):
        fluxos = sorted((RAIZ / ".github/workflows").glob("*.y*ml"))
        self.assertTrue(fluxos)
        for um in fluxos:
            with self.subTest(fluxo=um.name):
                self.assertNotIn("pull_request_target", um.read_text(encoding="utf-8"))

    def test_o_laco_so_abre_a_principal_e_nasce_desligado(self):
        texto, partes = jobs("loop")
        self.assertEqual(["next-step"], list(partes))
        self.assertNotIn("concurrency:", texto.split("jobs:")[0])
        self.assertIn("    concurrency:\n      group: agent-loop-", partes["next-step"])
        self.assertIn("vars.FABRICA_AGENTES == 'ligada' && vars.FABRICA_REVISAO == 'ligada'", texto)
        self.assertIn("head_repository.full_name == github.repository", texto)
        self.assertIn("\n  pull_request:\n    branches: [main]\n", texto)
        self.assertIn("github.event_name == 'pull_request'\n", texto)
        self.assertIn("opened, ready_for_review, converted_to_draft, synchronize, labeled, edited, unlabeled", texto)
        self.assertIn("github.event.workflow_run.conclusion == 'failure'", texto)
        self.assertNotIn("agent:loop", texto)
        self.assertNotIn("actions: write", texto)
        self.assertIn("          ref: ${{ github.event.repository.default_branch }}\n", texto)
        self.assertEqual(1, texto.count("actions/checkout@"))
        self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", texto)
        self.assertNotRegex(texto, r"--admin|run: .*\$\{\{")
        nomes = re.findall(r"(?m)^      - (\S.*)$", texto.split("types:")[0])
        primeiras = [um.read_text(encoding="utf-8").split("\n")[0] for um in (RAIZ / ".github/workflows").glob("*.yml")]
        for nome in nomes:
            self.assertEqual(1, primeiras.count(f"name: {nome}"), nome)
        self.assertEqual(4, len(nomes))
        self.assertIn("Freios", nomes)
        self.assertIn("Registro da PR", nomes)
        self.assertIn("checks: read", texto)
        self.assertEqual(["pull-requests"], re.findall(r"(?m)^ +([a-z-]+): write$", texto))
        self.assertIn("MUTACAO_PAT: ${{ secrets.FACTORY_PAT }}", texto)
        self.assertNotIn("GH_TOKEN: ${{ secrets.FACTORY_PAT }}", texto)
        self.assertIn("github.event.pull_request.head.ref || github.event.workflow_run.head_branch", texto)

    def test_o_que_roda_da_pr_junto_da_chave_tem_revisao_manual(self):
        parte = jobs("implement-pr")[1]["implement-pr"]
        self.assertIn('git archive "origin/$BASE_REF" .sandcastle scripts/fabrica scripts/freios', parte)
        self.assertIn('PYTHONPATH="$RUNNER_TEMP/fabrica" python3 -P -m scripts.fabrica.entrega', parte)
        ate_a_chave = parte[: parte.index("- name: Pack")]
        lidos = re.findall(r"(?:-r|--prefix|config core\.hooksPath|run: bash|bin/tsx) (\.?[\w-]+[\w./-]*)", ate_a_chave)
        base = "$RUNNER_TEMP/fabrica/scripts/"
        for uso in ("-r", "freios/requirements.txt"), ("-r", "video/requirements-montar.txt"), ("--prefix", "freios"):
            self.assertIn(f'{uso[0]} "{base}{uso[1]}"', ate_a_chave)
        self.assertEqual({".githooks"}, set(lidos))
        self.assertNotIn("python -m", ate_a_chave)
        for caminho in [
            ".githooks",
            ".sandcastle",
            "scripts/freios",
            "scripts/fabrica/blindar.sh",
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
                self.assertIsNotNone(porteiro.dos_arquivos([{"filename": arquivo}], conserto=True))
        self.assertIsNone(porteiro.dos_arquivos([{"filename": "scripts/video/montar.py"}]))

    def test_a_limpeza_da_chave_esta_na_configuracao_gerenciada(self):
        gerenciado = json.loads((RAIZ / "scripts/fabrica/claude-gerenciado.json").read_text(encoding="utf-8"))
        self.assertEqual("1", gerenciado["env"]["CLAUDE_CODE_SUBPROCESS_ENV_SCRUB"])
        for nome in FLUXOS:
            parte = jobs(nome)[1][nome]
            self.assertLess(parte.index("blindar.sh"), parte.index("secrets.CLAUDE_CODE_OAUTH_TOKEN"))


if __name__ == "__main__":
    unittest.main()
