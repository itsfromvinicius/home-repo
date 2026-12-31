import io
import json
import runpy
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from scripts.fabrica import levantamento as lv

d = lv.d
REDE = "fatal: unable to access 'u': Could not resolve host: h"


def execucao(numero, ramo="pi/a", head="aaa", conclusao="failure"):
    campos = {"databaseId": numero, "headBranch": ramo, "headSha": head, "conclusion": conclusao}
    return dict(campos, createdAt=f"2026-12-30T00:00:{numero:02d}Z")


class Gh:
    def __init__(self, listas=None, **extras):
        self.listas, self.logs, self.prs = listas or {}, extras.get("logs", {}), extras.get("prs", {})
        self.ilegiveis, self.pedidos = extras.get("ilegiveis", ()), []
        self.comentarios, self.revisoes = extras.get("comentarios", []), extras.get("revisoes", [])

    def __call__(self, *args):
        self.pedidos.append(args)
        if args[:2] == ("run", "list"):
            return json.dumps(self.listas.get(args[3], []))
        if args[0] == "api":
            return json.dumps([self.comentarios if "/comments" in args[1] else self.revisoes])
        if args[0] == "pr":
            chave = args[3] if args[1] == "list" else args[2]
            achada = self.prs.get(chave)
            if args[1] == "view":
                return json.dumps(achada)
            return json.dumps(achada if isinstance(achada, list) else [achada] if achada else [])
        numero = int(args[2])
        if numero in self.ilegiveis:
            raise subprocess.CalledProcessError(1, "gh")
        if "--log-failed" in args:
            return self.logs.get(numero, REDE)
        dados = {"event": "pull_request", "headBranch": "pi/a", "headSha": "a", "conclusion": "failure"}
        return json.dumps(dict(dados, jobs=[{"steps": []}]))


def pr(corpo="Door: two-way", etiquetas=()):
    etiquetas = [{"name": nome} for nome in etiquetas]
    return {"number": 7, "headRefOid": "abc1234", "body": corpo, "labels": etiquetas}


def um_fluxo(*execucoes, **extras):
    return Gh({"agent-review.yml": list(execucoes)}, **extras)


class Levantamento(unittest.TestCase):
    def causas(self, gh):
        return [achado.causa for _, achado in lv.levantar("2026-12-28", gh)]

    def test_junta_os_quatro_fluxos_em_ordem_de_hora_e_so_o_que_falhou(self):
        gh = Gh(
            {
                "agent-implement.yml": [
                    execucao(3),
                    execucao(9, conclusao="success"),
                    execucao(8, conclusao="skipped"),
                ],
                "agent-implement-pr.yml": [execucao(4, conclusao="cancelled")],
                "agent-review.yml": [execucao(1)],
                "agent-update-branch.yml": [execucao(2, conclusao="startup_failure")],
            }
        )
        linhas = lv.levantar("2026-12-28", gh)
        self.assertEqual([1, 2, 3, 4], [item["databaseId"] for item, _ in linhas])
        self.assertEqual("agent-update-branch.yml", linhas[1][0]["fluxo"])
        self.assertIn(">=2026-12-28", gh.pedidos[0])

    def test_os_limites_valem_na_ordem_das_execucoes_de_cada_pr(self):
        gh = um_fluxo(execucao(1), execucao(2), execucao(3, ramo="pi/b"))
        travadas = [achado.travada for _, achado in lv.levantar("2026-12-28", gh)]
        self.assertEqual([False, True, False], travadas)

    def test_pr_com_pergunta_ou_sem_volta_nao_recebe_destino_automatico(self):
        for caso in (pr(etiquetas=["needs-a-human"]), pr("Door: one-way")):
            with self.subTest(caso):
                self.assertEqual([d.DECISAO], self.causas(um_fluxo(execucao(1), prs={"pi/a": caso})))

    def test_pergunta_aberta_pela_revisao_tambem_conta(self):
        parecer = "Veredito: FINDINGS\nHead: abc1234\nMuda o produto: sim\nExige pessoa: sim"
        registro = {"body": parecer, "author_association": "OWNER"}
        for onde, quando in (("comentarios", "created_at"), ("revisoes", "submitted_at")):
            with self.subTest(onde):
                lido = {onde: [{**registro, quando: "2026-12-30T00:00:00Z"}]}
                self.assertEqual([d.DECISAO], self.causas(um_fluxo(execucao(1), prs={"pi/a": pr()}, **lido)))

    def test_pr_sem_pergunta_segue_o_destino_do_log(self):
        for caso in (pr(), pr("Door: two-way\nDoor: one-way"), dict(pr(), body=None)):
            with self.subTest(caso):
                self.assertEqual([d.PASSAGEIRA], self.causas(um_fluxo(execucao(1), prs={"pi/a": caso})))

    def test_vale_a_primeira_pr_listada_do_ramo(self):
        gh = um_fluxo(execucao(1), prs={"pi/a": [pr(), pr("Door: one-way")]})
        self.assertEqual([d.PASSAGEIRA], self.causas(gh))

    def test_pergunta_na_pr_nao_tira_o_defeito_da_issue(self):
        gh = um_fluxo(execucao(1, conclusao="startup_failure"), prs={"pi/a": pr("Door: one-way")})
        gh.logs[1] = "python3: No module named scripts.x"
        self.assertEqual([d.DEFEITO], self.causas(gh))

    def test_na_principal_a_pr_vem_do_log_e_cada_uma_tem_a_sua_conta(self):
        logs = {n: f"  PR_NUMBER: {n}\n{REDE}" for n in (1, 2)}
        prs = {"1": pr(), "2": pr("Door: one-way")}
        gh = um_fluxo(execucao(1, ramo="main"), execucao(2, ramo="main"), logs=logs, prs=prs)
        self.assertEqual([d.PASSAGEIRA, d.DECISAO], self.causas(gh))

    def test_na_principal_sem_pr_cada_execucao_tem_a_sua_conta(self):
        gh = um_fluxo(execucao(1, ramo="main"), execucao(2, ramo="main"))
        self.assertEqual([False, False], [a.travada for _, a in lv.levantar("2026-12-28", gh)])
        self.assertFalse([p for p in gh.pedidos if p[0] == "pr"])

    def test_log_ilegivel_vai_ao_chief_sem_parar_o_levantamento(self):
        gh = um_fluxo(execucao(1), execucao(2), ilegiveis=(1,))
        self.assertEqual([d.DESCONHECIDA, d.PASSAGEIRA], self.causas(gh))

    def test_texto_conta_destinos_e_junta_defeitos_iguais(self):
        falhas = [execucao(n, ramo=f"pi/{n}", conclusao="startup_failure") for n in range(1, 11)]
        logs = {n: "python3: No module named scripts.x | y" for n in range(1, 11)}
        saida = lv.texto(lv.levantar("2026-12-28", um_fluxo(*falhas, logs=logs)))
        self.assertIn("10 falhas\n- 10: abrir ou reaproveitar issue da Fábrica\n", saida)
        self.assertIn("10 defeitos da Fábrica em 1 chaves", saida)
        self.assertIn("| 1 | agent-review | defeito da Fábrica |", saida)
        self.assertIn("scripts.x ¦ y |", saida)

    def test_ramo_antes_da_principal_no_alfabeto_tambem_e_ramo(self):
        gh = um_fluxo(execucao(1, ramo="agent/x"), prs={"agent/x": pr("Door: one-way")})
        self.assertEqual([d.DECISAO], self.causas(gh))

    def test_a_chave_da_pr_na_principal_e_o_numero_dela(self):
        gh = um_fluxo(logs={1: "  PR_NUMBER: 12"}, prs={"12": pr()})
        self.assertEqual("#12", lv.anotar(execucao(1, ramo="main"), gh).pr)

    def test_so_defeito_entra_na_conta_de_defeitos(self):
        linhas = [
            ({"databaseId": n, "fluxo": "agent-review.yml"}, d.Diagnostico(causa, "c", "e" * 300))
            for n, causa in enumerate(d.DESTINOS)
        ]
        saida = lv.texto(linhas)
        self.assertIn("1 defeitos da Fábrica em 1 chaves", saida)
        self.assertIn("| " + "e" * 110 + " |", saida)

    def test_sem_data_o_comando_recusa(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            lv.main([], Gh())

    def test_o_comando_parte_de_verdade(self):
        with (
            patch("scripts.fabrica.estado.gh", lambda *args: "[]"),
            patch.object(sys, "argv", ["levantamento", "--desde", "2026-12-28"]),
            patch.dict(sys.modules),
            redirect_stdout(io.StringIO()) as saida,
        ):
            del sys.modules["scripts.fabrica.levantamento"]
            runpy.run_module("scripts.fabrica.levantamento", run_name="__main__")
        self.assertTrue(saida.getvalue().startswith("0 falhas\n0 defeitos"))


if __name__ == "__main__":
    unittest.main()
