import contextlib
import io
import json
import os
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.fabrica import registro_do_revisor as alvo

HEAD, OUTRO = "b" * 40, "c" * 40
CORPO = "**Atenção:** BAIXA\n\n**Categoria:** conserto\n\nCloses https://github.com/dono/repo/issues/7\n"
ACHADO = {
    "axis": "spec",
    "title": "nada chama | a peça",
    "path": "scripts/x.py",
    "line": 3,
    "repetition": 5,
    "danger": 3,
    "proof": "grep\nvazio",
    "security": False,
}


class Registro(unittest.TestCase):
    def setUp(self):
        self.head = HEAD
        self.publicados = []
        self.armada = None
        self.desarmes = []
        self.parecer = {"standards": "PASS", "spec": "PASS", "risk": "BAIXA", "findings": []}
        self.texto = "## Standards: PASS\nok\n\n## Spec: PASS\nok\n"

    def gravar(self, dados):
        self.assertEqual(self.head, dados["commit_id"])
        self.assertEqual("COMMENT", dados["event"])
        self.publicados.append(dados["body"])

    def pedir(self, metodo, caminho, dados=None):
        if metodo == "POST":
            self.assertEqual("pulls/12/reviews", caminho)
            return self.gravar(dados)
        return {
            "pulls/12": {
                "body": CORPO,
                "head": {"sha": self.head},
                "user": {"login": "dono"},
                "auto_merge": self.armada,
            },
            "pulls/12/files": [{"filename": "scripts/x.py"}],
            "pulls/12/reviews": [{"body": um, "author_association": "OWNER"} for um in self.publicados],
            "issues/12/comments": [],
        }[caminho.split("?")[0]]

    def processo(self, comando, **_):
        if comando[0] == "gh":
            self.assertEqual([], self.publicados)
            return self.desarmes.append(comando)
        with (
            contextlib.redirect_stdout(io.StringIO()) as dito,
            mock.patch.object(sys, "argv", comando[2:]),
            mock.patch.dict(os.environ, GITHUB_REPOSITORY="dono/repo", GITHUB_TOKEN="x"),
            self.assertRaises(SystemExit),
        ):
            runpy.run_module(comando[2], run_name="__main__")
        return mock.Mock(stdout=dito.getvalue())

    def rodar(self, left=HEAD):
        ambiente = {"PR_NUMBER": "12", "HEAD_SHA": HEAD, "LEFT_SHA": left, "GITHUB_RUN_ID": "9"}
        ambiente |= {"GITHUB_REPOSITORY": "dono/repo", "GITHUB_TOKEN": "x"}
        with tempfile.TemporaryDirectory() as pasta:
            Path(pasta, "review-findings.json").write_text(json.dumps(self.parecer), encoding="utf-8")
            Path(pasta, "review-verdict.md").write_text(self.texto, encoding="utf-8")
            with (
                mock.patch.object(alvo, "ACHADOS", f"{pasta}/achados.json"),
                mock.patch.object(alvo.Cliente, "pedir", side_effect=self.pedir),
                mock.patch.object(alvo, "subprocess", mock.Mock(run=self.processo)),
            ):
                return alvo.registrar(ambiente, Path(pasta))

    def test_rascunho_da_fabrica_sem_parecer_falha_e_pr_fora_do_laco_nao_publica(self):
        repo = "dono/repo"
        pr = {
            "draft": True,
            "labels": [{"name": "agent:loop"}],
            "state": "open",
            "base": {"ref": "main", "repo": {"default_branch": "main"}},
            "head": {"ref": "agent/issue-7-99", "repo": {"full_name": repo}},
            "body": "Built unattended by [this run](https://github.com/dono/repo/actions/runs/99).",
        }
        cliente = mock.Mock(repositorio=repo)
        cliente.pedir.return_value = pr
        with (
            mock.patch.object(alvo, "Cliente", return_value=cliente),
            mock.patch.object(alvo, "registrar") as registrar,
        ):
            registrar.side_effect = alvo.Recusa("sem parecer")
            self.assertEqual(1, alvo.main({"PR_NUMBER": "12"}))
            registrar.side_effect = None
            registrar.return_value = "Registro publicado."
            self.assertEqual(0, alvo.main({"PR_NUMBER": "12"}))
            registrar.reset_mock()
            pr["head"]["ref"] = "pi/outra"
            self.assertEqual(0, alvo.main({"PR_NUMBER": "12"}))
            registrar.assert_not_called()
            registrar.side_effect = alvo.Recusa("sem parecer")
            pr.update(draft=False, labels=[])
            registrar.reset_mock()
            self.assertEqual(0, alvo.main({"PR_NUMBER": "12"}))
            registrar.assert_not_called()
            pr["labels"] = [{"name": "agent:loop"}]
            self.assertEqual(1, alvo.main({"PR_NUMBER": "12"}))
            registrar.assert_called_once()

    def test_o_registro_usa_o_autor_da_pr(self):
        ambiente = {"PR_NUMBER": "12", "HEAD_SHA": HEAD, "GITHUB_RUN_ID": "9", "PR_AUTHOR": "outro"}
        with mock.patch.object(alvo.subprocess, "run") as executar:
            alvo.registrador(ambiente, self.parecer)
            comando = executar.call_args.args[0]
            self.assertEqual("outro", comando[comando.index("--autor") + 1])

    def test_sem_achado_publica_clean_no_head_exato(self):
        self.rodar()
        self.assertEqual(1, len(self.publicados))
        self.assertIn(
            f"Veredito: CLEAN\nHead: {HEAD}\nAutor: agent-implement\nRevisor: agent-review", self.publicados[0]
        )

    def test_produto_vem_do_parecer_e_nao_se_presume_nao(self):
        for valor in (None, "não", "sim", "dúvida"):
            if valor:
                self.parecer["product"] = valor
                self.parecer["requiresHuman"] = "não" if valor == "sim" else "sim"
            self.publicados = []
            self.rodar()
            self.assertIn(f"Muda o produto: {valor or 'dúvida'}", self.publicados[0])
            esperado = self.parecer.get("requiresHuman", "dúvida")
            self.assertIn(f"Exige pessoa: {esperado}", self.publicados[0])

    def test_merge_marcado_antes_e_desfeito_antes_do_registro_novo(self):
        self.rodar()
        self.assertEqual([], self.desarmes)
        self.publicados, self.armada = [], {"merge_method": "merge"}
        self.rodar()
        self.assertEqual([["gh", "pr", "merge", "12", "--disable-auto"]], self.desarmes)
        self.assertEqual(1, len(self.publicados))

    def test_mudancas_pedidas_publica_findings(self):
        self.parecer |= {"spec": "CHANGES REQUESTED", "findings": [ACHADO]}
        self.texto = self.texto.replace("Spec: PASS", "Spec: CHANGES REQUESTED")
        self.rodar()
        self.assertIn("Veredito: FINDINGS", self.publicados[0])
        self.assertIn(
            "scripts/x.py:3 | nada chama / a peça | Repetição: 5 | Perigo: 3 | Nota: 15 | Prova: grep vazio",
            self.publicados[0],
        )

    def test_quem_fez_commit_nao_se_aprova(self):
        self.assertIn("a próxima", self.rodar(left=OUTRO))
        self.assertEqual([], self.publicados)

    def test_head_que_mudou_durante_a_revisao_nao_recebe_registro(self):
        self.head = OUTRO
        self.assertIn("não vale", self.rodar())
        self.assertEqual([], self.publicados)

    def test_parecer_que_se_contradiz_ou_sem_secao_nao_vira_registro(self):
        for texto in (
            "## Standards: PASS\n",
            self.texto.replace("Spec: PASS", "Spec: CHANGES REQUESTED"),
            "",
            self.texto * 2,
        ):
            self.texto = texto
            with self.assertRaises(alvo.Recusa):
                self.rodar()
        self.texto = "## Standards: PASS\n\n## Spec: PASS\n"
        self.parecer["findings"] = [ACHADO]
        with self.assertRaises(alvo.Recusa):
            self.rodar()
        self.parecer |= {"findings": [], "spec": "CHANGES REQUESTED"}
        with self.assertRaises(alvo.Recusa):
            self.rodar()
        self.assertEqual([], self.publicados)

    def test_achado_de_seguranca_sai_sem_detalhe(self):
        self.parecer |= {"spec": "CHANGES REQUESTED", "findings": [{**ACHADO, "security": True}]}
        self.texto = self.texto.replace("Spec: PASS", "Spec: CHANGES REQUESTED")
        self.rodar()
        self.assertNotIn("nada chama", self.publicados[0])

    def test_troca_durante_a_publicacao(self):
        gravar = self.gravar

        def mudar(dados):
            gravar(dados)
            self.head = OUTRO

        with mock.patch.object(self, "gravar", mudar), self.assertRaises(alvo.Recusa):
            self.rodar()

    def test_registro_que_nao_aparece_na_pr_e_erro(self):
        with mock.patch.object(self, "gravar", lambda *_: None), self.assertRaises(alvo.Recusa):
            self.rodar()


if __name__ == "__main__":
    unittest.main()
