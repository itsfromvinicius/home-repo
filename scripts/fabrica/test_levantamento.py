import io
import json
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from scripts.fabrica import diagnostico as d
from scripts.fabrica import levantamento as lev


def execucao(numero, criada, **campos):
    base = {
        "databaseId": numero,
        "createdAt": criada,
        "headBranch": "agent/issue-1",
        "headSha": "abc",
        "displayTitle": "t",
        "url": f"https://x/runs/{numero}",
        "conclusion": "failure",
    }
    return {**base, **campos}


class Gh:
    def __init__(self, execucoes, logs, atras=1):
        self.execucoes, self.logs, self.atras, self.chamadas = execucoes, logs, atras, []
        self.prs = []

    def __call__(self, *argumentos):
        self.chamadas.append(argumentos)
        if argumentos[:2] == ("pr", "list"):
            return json.dumps(self.prs)
        if argumentos[:2] == ("pr", "view"):
            return json.dumps(self.prs[0] if self.prs else {})
        if argumentos[:2] == ("run", "list"):
            fluxo = argumentos[argumentos.index("--workflow") + 1]
            return json.dumps(self.execucoes.get(fluxo, []))
        if argumentos[:2] == ("run", "view"):
            return self.logs.get(argumentos[2], "")
        if "compare" in argumentos[1]:
            return str(self.atras)
        return "base123"


class Levantamento(unittest.TestCase):
    def test_junta_os_quatro_workflows_em_ordem_e_compara_o_ramo(self):
        gh = Gh(
            {
                "agent-review.yml": [execucao(2, "2026-12-31T10:00:00Z")],
                "agent-implement.yml": [execucao(1, "2026-12-30T10:00:00Z", headBranch="main", displayTitle="#5")],
            },
            {"1": "Error: read ECONNRESET", "2": "Missing required env var: PROTEGIDA"},
        )
        linhas = lev.levantar("2026-12-28", gh)
        self.assertEqual([p.destino for _, p in linhas], [d.REPETIR, d.ATUALIZAR])
        self.assertEqual([f.pr for f, _ in linhas], ["#5", "agent/issue-1"])
        listados = {c[c.index("--workflow") + 1] for c in gh.chamadas if c[:2] == ("run", "list")}
        self.assertEqual(listados, set(lev.FLUXOS))
        self.assertIn("repos/{owner}/{repo}/compare/abc...base123", [c[1] for c in gh.chamadas if c[0] == "api"])

    def test_ramo_em_dia_nao_esta_atras(self):
        gh = Gh(
            {"agent-review.yml": [execucao(2, "2026-12-31T10:00:00Z")]},
            {"2": "Missing required env var: PROTEGIDA"},
            atras=0,
        )
        self.assertEqual(lev.levantar("2026-12-28", gh)[0][1].destino, d.ISSUE)

    def test_log_ilegivel_vai_ao_chief_e_cancelada_nao_entra_como_maquina(self):
        def gh(*argumentos):
            if argumentos[:2] == ("run", "view"):
                raise lev.SemLeitura("sem log")
            return Gh({"agent-review.yml": [execucao(2, "2026-12-31T10:00:00Z")]}, {})(*argumentos)

        self.assertEqual(lev.levantar("2026-12-28", gh)[0][1].destino, d.CHIEF)

    def test_falha_ao_iniciar_conta_como_maquina(self):
        gh = Gh({"agent-review.yml": [execucao(2, "2026-12-31T10:00:00Z", conclusion="startup_failure")]}, {})
        self.assertEqual(lev.levantar("2026-12-28", gh)[0][1].destino, d.REPETIR)

    def test_pr_com_pergunta_ou_sem_volta_vai_para_quem_decide(self):
        for pr in (
            {"labels": [{"name": "needs-a-human"}], "body": ""},
            {"labels": [], "body": "- **Door:** one-way\n"},
        ):
            with self.subTest(pr):
                gh = Gh({"agent-review.yml": [execucao(2, "2026-12-31T10:00:00Z")]}, {"2": "FAILED (errors=1)"})
                gh.prs = [pr]
                self.assertEqual(lev.levantar("2026-12-28", gh)[0][1].destino, d.PERGUNTAR)

    def test_texto_conta_destinos_e_lista_cada_falha_sem_copiar_o_log(self):
        gh = Gh(
            {"agent-review.yml": [execucao(2, "2026-12-31T10:00:00Z"), execucao(3, "2026-12-31T11:00:00Z")]},
            {"2": "Your credit balance is too low SEGREDO-DO-LOG", "3": "algo estranho"},
        )
        texto = lev.texto(lev.levantar("2026-12-28", gh))
        self.assertIn("2 falhas: 0 com destino automático, 1 para quem decide, 1 para o chief.", texto)
        self.assertIn("| https://x/runs/2 | dono | perguntar | gasto |", texto)
        self.assertIn("| https://x/runs/3 | desconhecida | avisar o chief |", texto)
        self.assertNotIn("SEGREDO-DO-LOG", texto)

    def test_so_main_conta_como_execucao_sem_pr(self):
        for ramo, sem_pr in (("main", True), ("agent/x", False), ("pi/x", False)):
            with self.subTest(ramo):
                gh = Gh({}, {"2": "x"})
                lida = lev.ler_falha(execucao(2, "d", headBranch=ramo, displayTitle="#5"), gh)
                self.assertEqual((lida.sem_pr, lida.pr), (sem_pr, "#5" if sem_pr else ramo))
                self.assertEqual(any(c[:2] == ("pr", "list") for c in gh.chamadas), not sem_pr)
                self.assertFalse(lida.maquina_caiu)

    def test_atualizacao_de_ramo_conta_cada_pr_em_separado(self):
        execucoes = [execucao(n, f"d{n}", headBranch="main", displayTitle="Agent Update Branch") for n in (2, 3, 4)]
        logs = {
            "2": "j\tp\t2026-12-31T10:00:00Z   PR_NUMBER: 11\nError: read ECONNRESET",
            "3": "j\tp\t2026-12-31T10:00:00Z   PR_NUMBER: 12\nError: read ECONNRESET",
            "4": "Error: read ECONNRESET",
        }
        gh = Gh({"agent-update-branch.yml": execucoes}, logs)
        linhas = lev.levantar("2026-12-28", gh)
        self.assertEqual([p.destino for _, p in linhas], [d.REPETIR] * 3)
        self.assertEqual([f.pr for f, _ in linhas], ["#11", "#12", "https://x/runs/4"])
        self.assertEqual([c[2] for c in gh.chamadas if c[:2] == ("pr", "view")], ["11", "12"])

    def test_atualizacao_de_pr_com_pergunta_vai_para_quem_decide(self):
        execucoes = [execucao(2, "d", headBranch="main")]
        gh = Gh({"agent-update-branch.yml": execucoes}, {"2": "  PR_NUMBER: 11\nAutomatic merge failed"})
        gh.prs = [{"labels": [{"name": "needs-a-human"}], "body": ""}]
        self.assertEqual(lev.levantar("2026-12-28", gh)[0][1].destino, d.PERGUNTAR)

    def test_vale_a_pr_mais_nova_do_ramo(self):
        gh = Gh({}, {})
        gh.prs = [{"labels": [{"name": "needs-a-human"}]}, {"labels": []}]
        self.assertTrue(lev.pede_dono(lev.pr_do_ramo("pi/x", gh)))

    def test_comparacao_ilegivel_nao_diz_se_esta_atras(self):
        self.assertIsNone(lev.atras(execucao(2, "d"), Gh({}, {}, atras="?")))
        self.assertFalse(lev.atras(execucao(2, "d"), Gh({}, {}, atras=-1)))


class Comando(unittest.TestCase):
    def test_o_comando_parte_de_verdade(self):
        comando = [sys.executable, "-m", "scripts.fabrica.levantamento", "--help"]
        rodado = subprocess.run(comando, capture_output=True, encoding="utf-8", check=False)
        self.assertEqual((rodado.returncode, "--desde" in rodado.stdout), (0, True), rodado.stderr)

    def feito(self, codigo):
        return subprocess.CompletedProcess([], codigo, stdout="saiu", stderr="quebrou\n")

    def test_gh_devolve_a_saida_ou_diz_o_que_falhou(self):
        with mock.patch.object(lev.subprocess, "run", return_value=self.feito(0)) as rodou:
            self.assertEqual(lev.rodar_gh("run", "list", "-x"), "saiu")
        self.assertEqual(rodou.call_args.args[0], ["gh", "run", "list", "-x"])
        self.assertTrue(rodou.call_args.kwargs["capture_output"])
        self.assertFalse(rodou.call_args.kwargs["check"])
        with mock.patch.object(lev.subprocess, "run", return_value=self.feito(1)):
            with self.assertRaisesRegex(lev.SemLeitura, "^gh run list: quebrou$"):
                lev.rodar_gh("run", "list", "-x")

    def test_comando_imprime_o_levantamento_ou_sai_com_erro(self):
        saida, erro = io.StringIO(), io.StringIO()
        with mock.patch.object(lev, "levantar", return_value=[]) as levantou, redirect_stdout(saida):
            self.assertEqual(lev.main(["--desde", "2026-12-28"]), 0)
        levantou.assert_called_once_with("2026-12-28")
        self.assertIn("0 falhas", saida.getvalue())
        with mock.patch.object(lev, "levantar", side_effect=lev.SemLeitura("sem gh")), redirect_stderr(erro):
            self.assertEqual(lev.main(["--desde", "2026-12-28"]), 1)
        self.assertIn("sem gh", erro.getvalue())
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            lev.main([])


if __name__ == "__main__":
    unittest.main()
