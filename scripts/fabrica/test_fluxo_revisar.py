import re
import unittest
from pathlib import Path

FLUXOS = Path(__file__).parents[2] / ".github/workflows"
TERMINOU = 'contains(fromJSON(\'["success", "failure"]\'), github.event.workflow_run.conclusion)'


def trabalhos_de(texto):
    partes = re.split(r"(?m)^  (\w+):\n(?=    name:)", texto.split("\njobs:\n")[1])
    return dict(zip(partes[1::2], partes[2::2], strict=True))


def passos_de(trabalho):
    return re.split(r"(?m)^      - ", trabalho.split("    steps:\n")[1])[1:]


class Trabalhos(unittest.TestCase):
    def setUp(self):
        self.texto = (FLUXOS / "revisar.yml").read_text(encoding="utf-8")
        self.trabalhos = trabalhos_de(self.texto)

    def permissoes(self, nome):
        achado = re.search(r"(?m)^    permissions:(?: \{\}\n|\n((?:      .+\n)+))", self.trabalhos[nome])
        return set((achado[1] or "").split("\n")) - {""}

    def test_leu_todos_os_trabalhos(self):
        self.assertEqual(
            list(self.trabalhos), ["liberar", "agente", "porta", "escrita", "evidencia", "esperar", "juntar", "parar"]
        )

    def test_nenhum_checkout_e_da_pr(self):
        refs = re.findall(r"(?m)^          ref: (.+)$", self.texto)
        self.assertEqual(set(refs), {"${{ github.workflow_sha }}"})
        self.assertEqual(len(refs), self.texto.count("actions/checkout@"))
        self.assertNotIn("pull_request_target", self.texto)

    def test_a_chave_do_claude_so_chega_a_quem_nao_tem_permissao(self):
        com_chave = {
            nome: set(re.findall(r"secrets\.(\w+)", texto))
            for nome, texto in self.trabalhos.items()
            if "secrets." in texto
        }
        self.assertEqual(com_chave, {"agente": {"CLAUDE_CODE_OAUTH_TOKEN"}, "escrita": {"FACTORY_PAT"}})
        self.assertEqual(self.permissoes("agente"), set())
        self.assertNotIn("github.token", self.trabalhos["agente"])
        self.assertNotIn("artifact", self.texto)

    def test_quem_escreve(self):
        self.assertIn("\npermissions: {}\n", self.texto)
        escrevem = {nome for nome in self.trabalhos if any("write" in p for p in self.permissoes(nome))}
        self.assertEqual(escrevem, {"escrita", "evidencia", "esperar", "juntar", "parar"})
        self.assertEqual(
            {nome for nome in self.trabalhos if "      contents: write" in self.permissoes(nome)}, {"juntar"}
        )

    def test_o_agente_nao_tem_ferramenta_e_a_versao_e_fixa(self):
        self.assertIn('--tools "" --strict-mcp-config --setting-sources ""', self.trabalhos["agente"])
        self.assertRegex(self.trabalhos["agente"], r"claude-code@\d+\.\d+\.\d+")

    def test_nada_do_evento_entra_no_shell_e_toda_acao_e_presa(self):
        for texto in self.trabalhos.values():
            for passo in passos_de(texto):
                self.assertNotIn("${{", passo.partition("run:")[2])
            for acao in re.findall(r"uses: (.+)", texto):
                self.assertRegex(acao, r"\A[\w/-]+@[0-9a-f]{40}\Z")

    def test_revisao_recusada_nao_chama_agente_e_avisa_na_pr(self):
        self.assertIn("      recusada: ${{ steps.liberar.outputs.recusada }}\n", self.trabalhos["liberar"])
        self.assertIn(
            "    if: ${{ github.event_name == 'workflow_dispatch' || " + TERMINOU + " }}\n", self.trabalhos["liberar"]
        )
        self.assertIn(
            "needs.liberar.outputs.manual == '' && needs.liberar.outputs.recusada == '' && ", self.trabalhos["agente"]
        )
        self.assertIn("|| needs.liberar.outputs.recusada != '' ||", self.trabalhos["parar"])
        self.assertIn("          RECUSADA: ${{ needs.liberar.outputs.recusada }}\n", self.trabalhos["parar"])
        for nome in ("porta", "escrita", "juntar"):
            self.assertNotIn("\n    if:", self.trabalhos[nome])

    def test_o_merge_pede_etiqueta_pronta_e_chave_ligada(self):
        self.assertIn(
            "if: ${{ needs.escrita.outputs.destino == 'fabrica:na-fila-esperando-checks' && vars.FABRICA_MERGE == 'ligada' }}",
            self.trabalhos["esperar"],
        )
        self.assertIn(
            "\n  group: fabrica-revisar-${{ inputs.numero && format('pr-{0}', inputs.numero) || "
            + TERMINOU
            + " && github.event.workflow_run.head_branch || github.run_id }}\n  queue: max\n",
            self.texto,
        )


class Conserto(unittest.TestCase):
    def setUp(self):
        self.trabalhos = trabalhos_de((FLUXOS / "corrigir.yml").read_text(encoding="utf-8"))

    def test_o_agente_nao_ve_a_chave_que_escreve(self):
        com_chave = {
            nome: set(re.findall(r"secrets\.(\w+)", texto))
            for nome, texto in self.trabalhos.items()
            if "secrets." in texto
        }
        self.assertEqual(com_chave, {"agente": {"CLAUDE_CODE_OAUTH_TOKEN"}, "empurrar": {"FACTORY_PAT"}})
        self.assertEqual(self.trabalhos["agente"].count("GH_TOKEN: ${{ github.token }}"), 1)
        self.assertNotIn(": write", self.trabalhos["agente"])

    def test_fabrica_desligada_nao_fecha_tarefa(self):
        texto = (FLUXOS / "fechar-tarefas.yml").read_text(encoding="utf-8")
        trabalhos = trabalhos_de(texto)
        self.assertEqual(list(trabalhos), ["fechar"])
        self.assertIn(
            "\n    if: ${{ vars.FABRICA_MERGE == 'ligada' && github.event.pull_request.merged && ", trabalhos["fechar"]
        )
        self.assertNotIn("||", texto.split("    if: ", 1)[1].split("\n", 1)[0].split(" && (", 1)[0])

    def test_fabrica_desligada_nao_anota_o_sim_nem_junta(self):
        trabalhos = trabalhos_de((FLUXOS / "sim-do-dono.yml").read_text(encoding="utf-8"))
        self.assertEqual(list(trabalhos), ["sim", "juntar"])
        self.assertIn("\n    if: ${{ vars.FABRICA_REVISAO == 'ligada' }}\n", trabalhos["sim"])
        self.assertIn("needs.sim.outputs.aprovadas != '' && ", trabalhos["juntar"])
        self.assertIn(" && vars.FABRICA_MERGE == 'ligada' }}\n", trabalhos["juntar"])

    def test_conserto_recusado_nao_chega_a_quem_empurra(self):
        self.assertIn("    if: ${{ needs.liberar.outputs.head != '' && ", self.trabalhos["agente"])
        self.assertIn("    needs: [liberar, agente]\n", self.trabalhos["empurrar"])
        self.assertNotIn("\n    if:", self.trabalhos["empurrar"])

    def test_a_limpeza_da_chave_vem_antes_e_nada_da_pr_roda_antes_do_agente(self):
        passos = passos_de(self.trabalhos["agente"])
        com_chave = next(n for n, passo in enumerate(passos) if "secrets.CLAUDE_CODE_OAUTH_TOKEN" in passo)
        self.assertIn("        working-directory: casa\n", passos[com_chave])
        self.assertIn(
            "run: .sandcastle/node_modules/.bin/tsx .sandcastle/agent-workflows/conserto/conserto.ts\n",
            passos[com_chave],
        )
        self.assertIn(
            "        working-directory: casa\n        run: bash scripts/fabrica/blindar.sh ../pr\n",
            passos[com_chave - 1],
        )
        preparo = next(n for n, passo in enumerate(passos) if "npm install --global" in passo)
        abre = next(n for n, passo in enumerate(passos) if "          path: pr\n" in passo)
        self.assertLess(preparo, abre)
        self.assertIn("        working-directory: casa\n", passos[preparo])
        self.assertNotRegex(self.trabalhos["agente"], r"npm ci (?!--ignore-scripts)")
        na_pr = passos[abre + 1 : com_chave - 1]
        self.assertEqual(len(na_pr), 1)
        self.assertNotRegex(na_pr[0], r"python|npm|node |bash|tsx")
        self.assertLess(na_pr[0].index("git merge"), na_pr[0].index("core.hooksPath"))

    def test_o_que_sai_do_agente_passa_pela_busca_de_segredo_antes_do_artefato(self):
        agente = self.trabalhos["agente"]
        self.assertLess(agente.index("python3 -P -m scripts.fabrica.entrega guardar"), agente.index("upload-artifact"))

    def test_so_o_terceiro_conserto_sobe_de_modelo(self):
        raiz = FLUXOS.parents[1]
        roteiro = (raiz / ".sandcastle/agent-workflows/conserto/conserto.ts").read_text(encoding="utf-8")
        self.assertIn('claudeAgent(process.env.VEZ === "3" ? "review" : "implement")', roteiro)
        self.assertIn("VEZ: ${{ needs.liberar.outputs.vez }}", self.trabalhos["agente"])

    def test_repetir_so_o_que_falhou_nao_chama_agente(self):
        for fluxo in ("corrigir", "revisar"):
            agente = trabalhos_de((FLUXOS / f"{fluxo}.yml").read_text(encoding="utf-8"))["agente"]
            self.assertRegex(agente, r"(?m)^    if: \$\{\{ .+ && github\.run_attempt == 1 \}\}$")

    def test_so_o_agente_abre_o_codigo_da_pr(self):
        abrem = {nome for nome, texto in self.trabalhos.items() if "ref: ${{ needs.liberar.outputs.head }}" in texto}
        self.assertEqual(abrem, {"agente"})

    def test_nada_de_fora_entra_no_shell_e_toda_acao_e_presa(self):
        for texto in self.trabalhos.values():
            for passo in passos_de(texto):
                self.assertNotIn("${{", passo.partition("run:")[2])
            for acao in re.findall(r"uses: (.+)", texto):
                self.assertRegex(acao, r"\A[\w/-]+@[0-9a-f]{40}\Z")


if __name__ == "__main__":
    unittest.main()
