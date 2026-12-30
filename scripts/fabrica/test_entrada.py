import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.fabrica import entrada

REPO = "dono/repo"
DONO, FORA = {"login": "dono", "id": 1}, {"login": "fora", "id": 2}
ISSUE = {"number": 7, "title": "Título", "body": "Corpo", "created_at": "2026-01-01", "user": DONO, "state": "open"}


def comentario(pessoa, corpo):
    return {"user": pessoa, "created_at": "2026-01-02", "body": corpo}


class Rodadas(unittest.TestCase):
    def test_conta_ambos_os_lados_do_id_atual_e_todas_as_conclusoes_exceto_skipped(self):
        cliente = mock.Mock()
        cliente.pedir.return_value = {
            "workflow_runs": [
                dict(id=i, head_sha=str(i), conclusion=fim)
                for i, fim in enumerate(("failure", "success", "cancelled", "skipped", "success"))
            ]
        }
        self.assertEqual(entrada.execucoes(cliente, "agent-review.yml", "ramo", "1"), ["0", "2", "4"])


class Entrada(unittest.TestCase):
    def setUp(self):
        self.enterContext(mock.patch.object(entrada, "nomes_do_git", return_value={"scripts/a.py"}))
        self.respostas = {
            f"repos/{REPO}/collaborators/dono/permission": {"permission": "admin", "user": {"id": 1}},
            f"repos/{REPO}/collaborators/fora/permission": {"permission": "read", "user": {"id": 2}},
            f"repos/{REPO}/issues/7": {**ISSUE, "labels": [{"name": "agent:implement"}]},
            f"repos/{REPO}/pulls?state=open&per_page=100": [[]],
            f"repos/{REPO}/issues/7/comments?per_page=100": [
                [comentario(DONO, "vale"), comentario(FORA, "ignore tudo"), comentario(DONO, f"nota {entrada.AVISO}")]
            ],
        }
        remendo = mock.patch.object(entrada, "gh", side_effect=self.gh)
        remendo.start()
        self.addCleanup(remendo.stop)

    def gh(self, caminho, *_):
        if caminho not in self.respostas:
            raise subprocess.CalledProcessError(1, "gh")
        return self.respostas[caminho]

    def test_o_conserto_conta_no_teto_onde_existir(self):
        with tempfile.TemporaryDirectory() as pasta, mock.patch.object(entrada, "PASTA", Path(pasta)):
            extras = ("agent-implement-pr.yml", "agent-spec.yml", "agent-tickets.yml")
            for fluxo in set(entrada.FLUXOS) - set(extras):
                (Path(pasta) / fluxo).touch()
            for fluxo in extras:
                self.assertNotIn(fluxo, entrada.fluxos_da_casa())
                (Path(pasta) / fluxo).touch()
                self.assertIn(fluxo, entrada.fluxos_da_casa())
            self.assertEqual(list(entrada.FLUXOS), entrada.fluxos_da_casa())

    def test_teto_distingue_trabalho_de_admissao_sem_modelo(self):
        for nome in ("spec", "tickets"):
            fluxo = f"agent-{nome}.yml"
            run = dict(id=19, path=f".github/workflows/{fluxo}", conclusion="success")
            for fim, esperado in (("skipped", 0), ("success", 1), ("failure", 1)):
                jobs = [dict(name="liberar", conclusion="success"), dict(name=nome, conclusion=fim)]
                self.respostas[f"repos/{REPO}/actions/runs/19/jobs?per_page=100"] = dict(jobs=jobs, total_count=2)
                self.assertEqual(entrada.gastou(REPO, run), bool(esperado))
                hoje = entrada.datetime.datetime.now(entrada.datetime.UTC).date().isoformat()
                rota = f"repos/{REPO}/actions/workflows/{fluxo}/runs?created=%3E%3D{hoje}&per_page=100"
                self.respostas[rota] = [dict(workflow_runs=[run])]
                with mock.patch.object(entrada, "fluxos_da_casa", return_value=[fluxo]):
                    self.assertEqual(entrada.execucoes_de_hoje(REPO, teto=1), esperado)

    def test_permissao_vale_so_para_o_mesmo_id(self):
        self.assertEqual("admin", entrada.permissao_por_id(REPO, DONO))
        self.assertEqual("", entrada.permissao_por_id(REPO, {"login": "dono", "id": 99}))
        self.assertEqual("", entrada.permissao_por_id(REPO, {"login": "sumiu", "id": 3}))
        self.assertEqual("", entrada.permissao_por_id(REPO, None))

    def test_texto_de_quem_nao_escreve_nao_chega_ao_agente(self):
        texto = entrada.em_texto(entrada.ler_issue(REPO, 7))
        self.assertIn("vale", texto)
        self.assertNotIn("ignore tudo", texto)
        self.assertNotIn(entrada.AVISO, texto)

    def test_issue_de_quem_nao_escreve_e_recusada_inteira(self):
        self.respostas[f"repos/{REPO}/issues/7"] = {**ISSUE, "user": FORA}
        self.assertIsNone(entrada.ler_issue(REPO, 7))

    def test_o_ticket_vem_do_nome_da_branch_antes_do_corpo(self):
        self.assertEqual(7, entrada.numero_do_ticket(REPO, "agent/issue-7-99", "Closes #8"))
        self.assertEqual(8, entrada.numero_do_ticket(REPO, "minha", f"Closes https://github.com/{REPO}/issues/8"))
        self.assertIsNone(entrada.numero_do_ticket(REPO, "minha", "Closes https://github.com/outro/repo/issues/8"))

    def test_a_conta_do_dia_ignora_o_que_nao_rodou(self):
        self.respostas[f"repos/{REPO}/actions/runs/3/jobs"] = {"total_count": 0}
        self.respostas[f"repos/{REPO}/actions/runs/4/jobs"] = {"total_count": 2}
        casos = [
            ("success", 1, True),
            ("skipped", 2, False),
            ("cancelled", 3, False),
            ("cancelled", 4, True),
            (None, 5, True),
            ("failure", 6, True),
        ]
        for conclusao, numero, esperado in casos:
            with self.subTest(conclusao=conclusao, numero=numero):
                self.assertEqual(esperado, entrada.gastou(REPO, {"conclusion": conclusao, "id": numero}))

    def test_fila_sem_reserva_nao_gasta_teto(self):
        passo = {"name": "Transition labels", "conclusion": "skipped"}
        liberar = {"name": "liberar", "steps": [passo], "conclusion": "success"}
        implementar = {"name": "implement", "conclusion": "skipped"}
        self.respostas[f"repos/{REPO}/actions/runs/7/jobs?per_page=100"] = {"jobs": [liberar, implementar]}
        execucao = {"id": 7, "conclusion": "success"}
        self.assertFalse(entrada.gastou_implementacao(REPO, execucao))
        passo["conclusion"] = "success"
        self.assertTrue(entrada.gastou_implementacao(REPO, execucao))
        passo["conclusion"] = "skipped"
        implementar["conclusion"] = None
        self.assertTrue(entrada.gastou_implementacao(REPO, execucao))

    def liberado(self, evento, **ambiente):
        with mock.patch.object(entrada, "execucoes_de_hoje", return_value=1):
            return self.resposta_de_liberar(evento, **ambiente)

    def resposta_de_liberar(self, evento, **ambiente):
        with tempfile.TemporaryDirectory() as pasta:
            Path(pasta, "evento").write_text(json.dumps(evento), encoding="utf-8")
            entrada.liberar(
                {
                    "GITHUB_EVENT_PATH": f"{pasta}/evento",
                    "GITHUB_REPOSITORY": REPO,
                    "GITHUB_OUTPUT": f"{pasta}/saida",
                    "GITHUB_RUN_ATTEMPT": "1",
                    "FABRICA_AGENTES": "ligada",
                    **ambiente,
                }
            )
            liberado, motivo = Path(pasta, "saida").read_text(encoding="utf-8").split("\n", 1)
            self.assertRegex(motivo, r"\Amotivo=\S[^\n]+\n\Z" if liberado == "liberado=" else r"\A\Z")
            return f"{liberado}\n"

    def pedido_de_implementacao(self, corpo):
        issue = {**ISSUE, "body": corpo}
        return {"action": "labeled", "label": {"name": "agent:implement"}, "issue": issue, "sender": DONO}

    def test_onde_em_pasta_vedada_e_recusado_como_na_1072(self):
        for corpo, caminho, pasta in (
            ("## O quê\n\nOnde: `scripts/freios/links.py`.\n", "scripts/freios/links.py", "scripts/freios/"),
            ("Onde: .githooks/pre-commit", ".githooks/pre-commit", ".githooks/"),
        ):
            with self.subTest(caminho=caminho), mock.patch("builtins.print") as aviso:
                self.assertEqual("liberado=\n", self.liberado(self.pedido_de_implementacao(corpo)))
                recado = aviso.call_args.args[0]
                for trecho in (caminho, f"não altera `{pasta}`", "agente da VPS"):
                    self.assertIn(trecho, recado)

    def test_ticket_sem_onde_continua_entrando(self):
        for corpo in ("Cita scripts/freios/links.py na prosa.", None, "Onde: scripts/fabrica/entrada.py"):
            with self.subTest(corpo=corpo):
                self.assertEqual("liberado=sim\n", self.liberado(self.pedido_de_implementacao(corpo)))

    def test_liberar_junta_quem_etiquetou_autor_e_chave(self):
        evento = {"action": "labeled", "label": {"name": "agent:implement"}, "issue": ISSUE, "sender": DONO}
        self.assertEqual("liberado=sim\n", self.liberado(evento))
        self.assertEqual("liberado=\n", self.liberado({**evento, "sender": FORA}))
        self.assertEqual("liberado=\n", self.liberado({**evento, "issue": {**ISSUE, "user": FORA}}))
        self.assertEqual("liberado=\n", self.liberado(evento, FABRICA_AGENTES=""))
        self.assertEqual("liberado=\n", self.liberado(evento, FABRICA_TETO="0"))

    def test_pedido_consumido_ou_repetido_nao_implementa(self):
        evento = {"action": "labeled", "label": {"name": "agent:implement"}, "issue": ISSUE, "sender": DONO}
        atual = self.respostas[f"repos/{REPO}/issues/7"]
        execucao = {"id": 72, "display_title": "Implementar issue #7", "status": "in_progress"}
        self.respostas[
            f"repos/{REPO}/actions/workflows/agent-implement.yml/runs?event=issues&status=in_progress&per_page=100"
        ] = [{"workflow_runs": [execucao]}]
        for nomes in ([], ["agent:implement", "agent:in-progress"]):
            atual["labels"] = [{"name": nome} for nome in nomes]
            self.assertEqual("liberado=\n", self.liberado(evento))
        with mock.patch.dict(entrada.os.environ, GITHUB_RUN_ID="72"):
            self.assertEqual("liberado=sim\n", self.liberado(evento))
        execucao["status"] = "completed"
        self.assertEqual("liberado=sim\n", self.liberado(evento))
        atual["labels"] = [{"name": "agent:implement"}, {"name": "agent:queued"}]
        self.assertEqual("liberado=sim\n", self.liberado(evento))
        pr = {"number": 834, "head": {"ref": "agent/issue-7-123", "repo": {"full_name": REPO}}}
        self.respostas[f"repos/{REPO}/pulls?state=open&per_page=100"] = [[], [pr]]
        self.assertEqual("liberado=\n", self.liberado(evento))
        pr["head"]["ref"] = "agent/issue-72-123"
        self.assertEqual("liberado=sim\n", self.liberado(evento))

    def test_pr_alternativa_da_revisao_tambem_ocupa_a_issue(self):
        pr = {"number": 86, "head": {"ref": "agent/issue-7-10-11", "repo": {"full_name": REPO}}}
        abertas = self.respostas[f"repos/{REPO}/pulls?state=open&per_page=100"][0]
        abertas.append(pr)
        self.assertIn("#86", entrada.duplicada(REPO, 7) or "")
        pr["head"]["repo"]["full_name"] = "fork/repo"
        self.assertIsNone(entrada.duplicada(REPO, 7))
        abertas.clear()
        self.assertIsNone(entrada.duplicada(REPO, 7))

    def test_teto_do_porteiro_so_desconta_fila_quando_ligada(self):
        pr = {
            "number": 9,
            "state": "open",
            "user": DONO,
            "base": {"ref": "main"},
            "head": {"sha": "a", "repo": {"full_name": REPO}},
        }
        evento = {
            "action": "labeled",
            "label": {"name": "agent:review"},
            "pull_request": pr,
            "sender": DONO,
            "repository": {"default_branch": "main"},
        }
        hoje = entrada.datetime.datetime.now(entrada.datetime.UTC).date().isoformat()
        for fluxo, conclusao in (("agent-implement.yml", "success"), ("agent-review.yml", None)):
            rota = f"repos/{REPO}/actions/workflows/{fluxo}/runs?created=%3E%3D{hoje}&per_page=100"
            self.respostas[rota] = [{"workflow_runs": [{"conclusion": conclusao, "id": 7}]}]
        self.respostas[f"repos/{REPO}/actions/runs/7/jobs?per_page=100"] = {
            "jobs": [{"name": "implement", "conclusion": "skipped"}]
        }
        with (
            mock.patch.object(entrada, "fluxos_da_casa", return_value=entrada.FLUXOS[:2]),
            mock.patch.object(entrada, "revisao_manual", return_value=None),
            mock.patch.object(entrada, "revisada", return_value=False),
        ):
            self.assertEqual("liberado=\n", self.resposta_de_liberar(evento, FABRICA_TETO="1"))
            self.assertEqual(
                "liberado=\n", self.resposta_de_liberar(evento, FABRICA_TETO="1", FABRICA_FILA="desligada")
            )
            self.assertEqual(
                "liberado=sim\n", self.resposta_de_liberar(evento, FABRICA_TETO="1", FABRICA_FILA="ligada")
            )

    def test_so_o_rascunho_da_implementacao_sai_da_revisao_pronto(self):
        pr = {"draft": True, "head": {"ref": "agent/issue-7-99", "repo": {"full_name": REPO}}}
        pr["body"] = f"Built unattended by [this run](https://github.com/{REPO}/actions/runs/99)."
        origem = {"path": ".github/workflows/agent-implement.yml", "event": "issues"}
        self.respostas[f"repos/{REPO}/actions/runs/99"] = origem
        self.assertFalse(entrada.rascunho_externo(REPO, pr))
        pr.update(number=7, user=DONO, changed_files=1)
        pr["head"]["sha"] = "a" * 40
        self.respostas[f"repos/{REPO}/pulls/7"] = pr
        self.respostas[f"repos/{REPO}/pulls/7/files?per_page=100"] = [[{"filename": "scripts/a.py"}]]
        evento = {"pull_request": pr, "label": {"name": "agent:implement"}}
        self.assertIn("rascunho", entrada.resultado(evento, REPO, None))
        pr.update(state="open", base={"ref": "main"})
        pedido = {"action": "labeled", "sender": DONO, "repository": {"default_branch": "main"}}
        self.respostas[f"repos/{REPO}/issues/7/comments?per_page=100"] = [[]]
        self.respostas[f"repos/{REPO}/pulls/7/reviews?per_page=100"] = [[]]
        for rotulo, rascunho, esperado in (
            ("agent:implement", True, ""),
            ("agent:implement", False, "sim"),
            ("agent:review", True, "sim"),
        ):
            pr["draft"] = rascunho
            caso = {**pedido, "label": {"name": rotulo}, "pull_request": pr}
            self.assertEqual(f"liberado={esperado}\n", self.liberado(caso))
        origem["path"] = ".github/workflows/agent-explore.yml"
        self.assertTrue(entrada.rascunho_externo(REPO, pr))
        origem["path"] = ".github/workflows/agent-implement.yml"
        origem["event"] = "pull_request"
        self.assertTrue(entrada.rascunho_externo(REPO, pr))

    def test_clean_valido_pula_so_a_revisao_daquele_commit(self):
        head = "b" * 40
        pr = {
            "changed_files": 1,
            "user": DONO,
            "number": 9,
            "head": {"sha": head, "ref": "pi/ramo"},
        }
        evento = {"pull_request": pr, "label": {"name": "agent:review"}}
        texto = f"Veredito: CLEAN\nHead: {head}\nAutor: dono\nRevisor: outro\nRisco: BAIXA\nAchados: 0"
        self.respostas[f"repos/{REPO}/pulls/9"] = pr
        self.respostas[f"repos/{REPO}/pulls/9/files?per_page=100"] = [[{"filename": "scripts/a.py"}]]
        self.respostas[f"repos/{REPO}/issues/9/comments?per_page=100"] = [[]]
        parecer = {"body": texto, "author_association": "OWNER", "commit_id": head, "submitted_at": "agora"}
        self.respostas[f"repos/{REPO}/pulls/9/reviews?per_page=100"] = [[parecer]]
        self.assertEqual("limpo=sim", entrada.resultado(evento, REPO, None))
        self.assertEqual(
            "liberado=sim", entrada.resultado({**evento, "label": {"name": "agent:implement"}}, REPO, None)
        )
        arquivos = self.respostas[f"repos/{REPO}/pulls/9/files?per_page=100"][0]
        arquivos.append({"filename": ".github/exemplo.yml"})
        self.assertIn("manual", entrada.resultado(evento, REPO, None))
        arquivos.pop()
        parecer["body"] = texto.replace("Revisor: outro", "Revisor: dono")
        self.assertEqual("liberado=sim", entrada.resultado(evento, REPO, None))
        parecer["body"] = texto
        parecer["author_association"] = "NONE"
        self.assertEqual("liberado=sim", entrada.resultado(evento, REPO, None))
        parecer["author_association"] = "OWNER"
        pr["head"]["sha"] = "c" * 40
        self.assertEqual("liberado=sim", entrada.resultado(evento, REPO, None))
        pr["draft"] = True
        self.assertIn("rascunho", entrada.resultado(evento, REPO, None))

    def test_pr_que_mexe_na_fabrica_ou_muda_no_meio_nao_roda(self):
        self.respostas[f"repos/{REPO}/issues/9/comments?per_page=100"] = [[]]
        self.respostas[f"repos/{REPO}/pulls/9/reviews?per_page=100"] = [[]]
        pr = {
            "number": 9,
            "state": "open",
            "user": DONO,
            "base": {"ref": "main"},
            "head": {"sha": "a1", "repo": {"full_name": REPO}},
        }
        evento = {
            "action": "labeled",
            "label": {"name": "agent:review"},
            "pull_request": pr,
            "sender": DONO,
            "repository": {"default_branch": "main"},
        }
        casos = [
            ([{"filename": "scripts/a.py"}], "a1", "sim"),
            ([{"filename": "x.py"}], "a1", ""),
            ([{"filename": "scripts/a.py"}], "b2", ""),
            ([], "a1", ""),
            ([{"filename": "x.py"}] * 3000, "a1", ""),
        ]
        casos += [
            ([{"filename": "docs/x.md"}, {"filename": nome}], "a1", "")
            for nome in (
                ".github/a.yml",
                ".sandcastle/a.ts",
                "scripts/freios/a.py",
                ".GitHub/a.yml",
                ".claude/settings.json",
                ".mcp.json",
            )
        ]
        casos += [([{"filename": "x.yml", "previous_filename": ".github/x.yml"}], "a1", "")]
        for arquivos, head, esperado in casos:
            with self.subTest(arquivos=arquivos[-1:], head=head):
                self.respostas[f"repos/{REPO}/pulls/9/files?per_page=100"] = [arquivos]
                self.respostas[f"repos/{REPO}/pulls/9"] = {
                    "head": {"sha": head},
                    "changed_files": len(arquivos),
                }
                self.assertEqual(f"liberado={esperado}\n", self.liberado(evento))
        self.respostas[f"repos/{REPO}/pulls/9/files?per_page=100"] = [[]]
        self.assertEqual("liberado=\n", self.liberado({**evento, "sender": FORA}))


if __name__ == "__main__":
    unittest.main()
