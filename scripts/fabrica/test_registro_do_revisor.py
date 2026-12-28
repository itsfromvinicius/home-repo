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

    def test_sem_achado_publica_clean_no_head_exato(self):
        self.rodar()
        self.assertEqual(1, len(self.publicados))
        self.assertIn(
            f"Veredito: CLEAN\nHead: {HEAD}\nAutor: agent-implement\nRevisor: agent-review", self.publicados[0]
        )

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


class Saida(unittest.TestCase):
    def sair(self, registrar, ramo="agent/issue-7-99", rascunho=True):
        casa = {"full_name": "dono/repo", "default_branch": "main"}
        pr = {
            "state": "open",
            "draft": rascunho,
            "labels": [{"name": "agent:loop"}],
            "head": {"ref": ramo, "repo": casa},
            "base": {"ref": "main", "repo": casa},
            "body": "Built unattended by [this run](https://github.com/dono/repo/actions/runs/99).",
        }
        ambiente = {"PR_NUMBER": "12", "GITHUB_REPOSITORY": "dono/repo", "GITHUB_TOKEN": "x"}
        with (
            contextlib.redirect_stdout(io.StringIO()) as dito,
            mock.patch.object(alvo.Cliente, "pedir", return_value=pr),
            mock.patch.object(alvo, "registrar", registrar),
        ):
            return alvo.main(ambiente), dito.getvalue()

    def test_pr_da_fabrica_sem_parecer_falha_mesmo_em_rascunho(self):
        for rascunho in (True, False):
            with self.subTest(rascunho=rascunho):
                recusar = mock.Mock(side_effect=alvo.Recusa("sem parecer"))
                self.assertEqual((1, "::error::sem parecer\n"), self.sair(recusar, rascunho=rascunho))

    def test_rascunho_da_fabrica_com_parecer_registra_e_passa(self):
        registrar = mock.Mock(return_value="Registro publicado.")
        self.assertEqual((0, "Registro publicado.\n"), self.sair(registrar))

    def test_rascunho_de_fora_da_fabrica_nao_registra(self):
        registrar = mock.Mock()
        self.assertEqual((0, ""), self.sair(registrar, ramo="pi/outra"))
        registrar.assert_not_called()


if __name__ == "__main__":
    unittest.main()
