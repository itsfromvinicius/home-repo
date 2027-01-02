import os
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

from scripts.fabrica import entrega, liberacao, test_entrega
from scripts.fabrica.test_fluxos_dos_agentes import RAIZ, jobs
from scripts.freios.registro_da_pr import faltas_do_cartao
from scripts.freios.test_cartao_da_pr import CARTAO


def comando(job, nome):
    passo = jobs("implement")[1][job].split("      - name: " + nome + "\n")[1].split("      - name:")[0]
    return textwrap.dedent(passo.split("        run: |\n")[1])


class Publicacao(unittest.TestCase):
    setUp = test_entrega.Entrega.setUp
    git = test_entrega.Entrega.git
    commit = test_entrega.Entrega.commit
    passar = test_entrega.Entrega.passar
    saida = test_entrega.Entrega.saida

    def test_do_prompt_ao_corpo_publicado(self):
        prompt = (RAIZ / ".sandcastle/agent-workflows/implement/prompt.md").read_text(encoding="utf-8")
        linhas = [s for s in prompt.split("`") if s.startswith("Entrega:")]
        self.assertEqual(len(linhas), 3)
        integral, falta_a_prova, parcial = linhas
        self.assertEqual(liberacao.CAMPO, falta_a_prova)
        anterior = self.commit("b", "antes")
        head = self.commit("b", "depois")
        certa = integral.replace("<SHA>", head)

        def resumo(linha, falta="nada."):
            cartao = CARTAO.replace("Sem issue", "").replace("parada real.", falta)
            corpo = cartao.replace("## Summary", "## Summary\n" + linha)
            self.assertEqual(faltas_do_cartao(corpo), [])
            return corpo

        casos = {
            "integral.md": (resumo(certa), "Closes"),
            "parcial.md": (resumo(parcial + "\nFalta testar.", "parada real."), "Refs"),
            "anterior.md": (resumo(integral.replace("<SHA>", anterior)), "Refs"),
            "ausente.md": (resumo("Sem declaração."), "Refs"),
            "falta-prova.md": (resumo(falta_a_prova, "caso real."), "Refs"),
            "ressalva.md": (resumo(certa + "\nProva parcial."), "Closes"),
            "dupla.md": (resumo(certa + "\nEntrega: parcial"), "Refs"),
            "pendente.md": (resumo(certa, "critério 2 não verificado"), "Refs"),
            "duvida.md": (resumo(certa, "talvez nada"), "Refs"),
            "sem-cartao.md": (certa, "Refs"),
        }
        for nome, (corpo, _) in casos.items():
            (self.raiz / nome).write_text(corpo, encoding="utf-8")
        self.passar(*(self.raiz / nome for nome in casos))
        recebido = self.saida().splitlines()[0].removeprefix("head=")
        self.assertEqual(head, recebido)
        for nome, (_, link) in casos.items():
            with self.subTest(caso=nome):
                self.conferir_publicacao(nome, recebido, link)

    def conferir_publicacao(self, nome, head, link):
        passo = comando("publish", "Open the pull request").replace(
            "${{ github.event.repository.default_branch }}", "main"
        )
        shell = """
        gh() {
          [[ $1 == issue ]] && return 0
          [[ $1 == pr && $2 == create ]] || return 1
          while (($#)); do
            if [[ $1 == --body-file ]]; then cp "$2" publicado; return; fi
            shift
          done
          return 1
        }
        """
        env = dict(PYTHONPATH=str(RAIZ), HEAD_SHA=head, GH_REPO="a/b", ISSUE_NUMBER="7", BRANCH="pr", RUN_URL="url")
        env["GITHUB_OUTPUT"] = "saida"
        (self.raiz / "pacote" / nome).rename("pr-body.md")
        subprocess.run(["bash", "-c", shell + passo.replace("/tmp/", "./")], env=env, check=True)
        linhas = Path("publicado").read_text(encoding="utf-8").splitlines()
        Path("publicado").unlink()
        self.assertEqual([s for s in linhas if "/issues/" in s], [f"{link} https://github.com/a/b/issues/7"])


class Tempo(unittest.TestCase):
    def finalizar(self, estado, prazo="", link=""):
        env = dict(JOB_STATUS=estado, TEMPO=prazo, PARCIAL=link, ISSUE_NUMBER="994", RUN_URL="https://example.org/run")
        shell = 'gh() { echo "$*"; }\n'
        shell += comando("finish", "Transition ticket") + "\n" + comando("finish", "Report back on the ticket")
        with tempfile.TemporaryDirectory() as pasta:
            gh = Path(pasta) / "gh"
            gh.write_text('#!/bin/sh\nif [ "$2" = view ]; then echo agent:in-progress; else echo "$*" >> "$LOG"; fi\n')
            gh.chmod(0o700)
            log = Path(pasta) / "log"
            env.update(PATH=f"{pasta}:{os.environ['PATH']}", LOG=str(log), PYTHONPATH=str(RAIZ))
            feito = subprocess.run(["bash", "-e", "-c", shell], check=True, capture_output=True, text=True, env=env)
            return log.read_text() + feito.stdout

    def test_cancelamento_bloqueia_e_explica(self):
        for estado in ("cancelled", "failure"):
            texto = self.finalizar(estado)
            self.assertIn(
                "issue edit 994 --add-label agent:blocked\nissue edit 994 --remove-label agent:in-progress", texto
            )
            self.assertIn("chief", texto)
            self.assertIn("https://example.org/run", texto)
            self.assertNotIn("commits.bundle", texto)
        self.assertNotIn("agent:blocked", self.finalizar("success"))

    def test_tempo_esgotado_guarda_sem_publicar(self):
        partes = jobs("implement")[1]
        job = partes["implement"]
        self.assertIn("timeout-minutes: 45", job)
        with tempfile.TemporaryDirectory() as pasta:
            saida = Path(pasta) / "saida"
            script = 'timeout() { [[ "$3" = 38m ]] && return 124; return 2; }\n' + comando(
                "implement", "Build the ticket"
            )
            feito = subprocess.run(["bash", "-e", "-c", script], env=dict(GITHUB_OUTPUT=str(saida)), check=False)
            self.assertEqual(124, feito.returncode)
            self.assertEqual("tempo=sim", saida.read_text().strip())
        self.assertIn("always() && (steps.build.outcome == 'failure' || steps.build.outcome == 'cancelled')", job)
        self.assertIn("always() && steps.pack.outputs.pacote == 'sim'", job)
        self.assertIn("steps.rescue.outputs.artifact-url", job)
        self.assertIn('scripts/fabrica/selar.py "$GITHUB_SHA"', job)
        self.assertIn("scripts.fabrica.entrega parcial", job)
        self.assertIn("path: ${{ runner.temp }}/resgate/commits.bundle", job)
        self.assertIn("contains(needs.*.result, 'cancelled') && 'cancelled'", partes["finish"])
        self.assertIn("needs.implement.outputs.parcial", partes["finish"])
        self.assertNotIn("parcial", partes["publish"])
        texto = self.finalizar("failure", "sim", "https://example.org/resgate")
        for trecho in ("agent:blocked", "38 min", "commits.bundle", "https://example.org/resgate"):
            self.assertIn(trecho, texto)

    def test_so_declara_integral_depois_da_prova_no_ultimo_commit(self):
        prompt = " ".join((RAIZ / ".sandcastle/agent-workflows/implement/prompt.md").read_text().split())
        for regra in (
            "first line immediately after the `## Summary` heading",
            "Only if you met and proved **every** issue criterion",
            "full 40-character output of `git rev-parse HEAD`",
            "when in doubt, write `Entrega: parcial`",
            "what remains to be built",
            "proof that can only exist after the merge is not parcial",
            "Only the `Entrega` field decides",
        ):
            self.assertIn(regra, prompt)

    def test_cartao_sem_resposta_inequivoca_nao_fecha(self):
        head = "b" * 40
        corpo = CARTAO.replace("Sem issue", f"Entrega: integral {head}")
        for valor, esperado in [
            ("NADA.", "Closes"),
            ("Nada?", "Refs"),
            ("nada, exceto a leitura", "Refs"),
            ("", "Refs"),
            ("nada.\nFalta provar: cenário 2", "Refs"),
        ]:
            with self.subTest(valor=valor):
                self.assertEqual(entrega.vinculo(corpo.replace("parada real.", valor), head), esperado)

    def test_instrucao_limita_o_custo(self):
        prompt = " ".join((RAIZ / ".sandcastle/agent-workflows/implement/prompt.md").read_text().split())
        for trecho in (
            "fail before",
            "Commit as soon",
            "only the changed module",
            "scripts.mutar --aqui --base origin/{{BASE_REF}} --prazo 240",
            "Two runs at most",
            "Skip it if time is short",
            "does not hold the pull request",
        ):
            self.assertIn(trecho, prompt)
