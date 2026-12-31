import json
import os
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.fabrica import conduzir, ponte_rodada, rodada
from scripts.fabrica.entrega import Recusa
from scripts.fabrica.test_rodada import comentario, proposta
from scripts.freios.github_api import ErroDoGitHub


class Github:
    repositorio = "a/b"

    def __init__(self):
        self.comentarios = []
        self.documentos = {}
        self.prs = []
        self.sha = None
        self.autor = {"id": 1, "type": "User"}
        self.issue = dict(
            number=7,
            title="Frete",
            state="open",
            body="Prazo?",
            user=self.autor,
            labels=[{"name": "agent:grilling"}, {"name": "wayfinder:grilling"}],
            parent_issue_url="https://api.github.com/repos/a/b/issues/2",
        )
        self.mapa = dict(number=2, state="open", labels=[{"name": "wayfinder:map"}], body="## Decisions so far")

    def todas(self, rota):
        assert rota == "issues/7/comments"
        return self.comentarios

    def pedir(self, metodo, rota, dados=None):
        if metodo == "GET":
            return self.ler(rota)
        assert metodo == "POST"
        if rota == "issues/7/comments":
            self.comentarios.append(comentario(len(self.comentarios) + 1, dados["body"]))
        elif rota == "git/trees":
            self.documentos.update({x["path"]: x["content"] for x in dados["tree"]})
            return {"sha": "tree"}
        elif rota == "git/commits":
            return {"sha": "commit"}
        elif rota == "git/refs":
            self.sha = dados["sha"]
        elif rota == "pulls":
            self.prs.append(dados)
        else:
            raise AssertionError(rota)

    def ler(self, rota):
        if rota == "git/ref/heads/entrevista/7":
            if not self.sha:
                raise ErroDoGitHub("o GitHub respondeu 404 a " + rota)
            return {"object": {"sha": self.sha}}
        return {
            "issues/7": dict(self.issue, comments=len(self.comentarios)),
            "issues/2": self.mapa,
            "git/commits/base": {"tree": {"sha": "tree"}},
            "git/trees/tree?recursive=1": {"truncated": False, "tree": []},
            "pulls?state=all&head=a:entrevista/7": self.prs,
            "compare/main...commit": {"files": [{"filename": "GLOSSARY.md", "status": "added"}]},
        }[rota]


class DuasRodadas(unittest.TestCase):
    def setUp(self):
        self.git = Github()
        self.contar = conduzir.entrada.execucoes_de_hoje
        raiz = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.evento = raiz / "evento"
        self.saida = raiz / "proposta"
        self.sinal = raiz / "sinal"
        self.enterContext(
            patch.dict(os.environ, GITHUB_EVENT_PATH=str(self.evento), GITHUB_OUTPUT=str(self.sinal), GITHUB_SHA="base")
        )
        self.enterContext(
            patch.multiple(conduzir, ENTRADA=raiz / "entrada", SAIDA=self.saida, Cliente=lambda _: self.git)
        )
        self.enterContext(
            patch.multiple(
                conduzir.entrada,
                livre=lambda *_: True,
                gh=lambda *_: self.git.autor,
                permissao_por_id=lambda *_: "write",
                execucoes_de_hoje=lambda *a, **k: 1,
            )
        )
        self.enterContext(patch.object(conduzir.etapa, "privacidade"))
        self.fechar = self.enterContext(patch.object(conduzir.passo_do_mapa, "fechar", create=True, return_value=None))

    def evento_de(self, dados, **evento):
        self.evento.write_text(json.dumps(dict(evento, issue=self.git.issue, sender=self.git.autor)), encoding="utf-8")
        self.sinal.write_text("", encoding="utf-8")
        conduzir.main("preparar")
        self.assertEqual(self.sinal.read_text(encoding="utf-8").strip(), "gerar=sim" if dados else "gerar=nao")
        self.saida.write_text(json.dumps(dados), encoding="utf-8")
        conduzir.main("apply")

    def preparar(self):
        self.evento.write_text(json.dumps(dict(issue=self.git.issue, sender=self.git.autor)), encoding="utf-8")
        conduzir.main("preparar")

    def test_cli_filho_sem_mapa_avisa_apenas_ao_aplicar(self):
        self.git.issue.pop("parent_issue_url")
        self.evento.write_text(json.dumps(dict(issue=self.git.issue, sender=self.git.autor)), encoding="utf-8")
        with (
            patch("scripts.freios.github_api.Cliente", return_value=self.git),
            patch.object(sys, "argv", ["conduzir", "preparar"]),
        ):
            runpy.run_path(conduzir.__file__, run_name="__main__")
            self.assertEqual(self.sinal.read_text(encoding="utf-8"), "gerar=nao\n")
            self.assertEqual(self.git.comentarios, [])
            sys.argv[1] = "apply"
            runpy.run_path(conduzir.__file__, run_name="__main__")
        self.assertIn("mapa aberto", self.git.comentarios[0]["body"])

    def test_mudanca_do_ticket_descarta_proposta(self):
        for titulo in ("A", "Z"):
            with self.subTest(titulo=titulo):
                self.git.issue["title"] = "Frete ágil"
                self.preparar()
                self.assertIn("Frete ágil", conduzir.ENTRADA.read_text(encoding="utf-8"))
                self.saida.write_text(json.dumps(proposta()), encoding="utf-8")
                self.git.issue["title"] = titulo
                with self.assertRaises(Recusa):
                    conduzir.main("apply")
                self.assertEqual(self.git.comentarios, [])

    def test_teto_conta_a_execucao_atual(self):
        with patch.multiple(
            conduzir.entrada, execucoes_de_hoje=self.contar, fluxos_da_casa=lambda: ["agent-entrevista.yml"]
        ):
            for teto, total in [(0, 0), (2, 2), (2, 3)]:
                with self.subTest(teto=teto, total=total):
                    self.verificar_teto(teto, total)

    def verificar_teto(self, teto, total):
        execucoes = [dict(conclusion="in_progress")] * total
        if total == teto and total:
            execucoes.append(dict(conclusion="cancelled", id=4))

        def gh(rota, *_):
            if rota.endswith("/jobs"):
                return {"total_count": 0}
            return self.git.autor if rota == "user" else [dict(workflow_runs=execucoes)]

        with patch.dict(os.environ, FABRICA_TETO=str(teto)), patch.object(conduzir.entrada, "gh", gh):
            if teto and total <= teto:
                self.preparar()
                self.assertEqual(self.sinal.read_text(encoding="utf-8"), "gerar=sim\n")
            else:
                with self.assertRaises(Recusa):
                    self.preparar()

    def test_nao_troca_tipo_apos_abrir_entrevista(self):
        self.git.comentarios = [comentario(1, "<!-- entrevista wayfinder 1 destino -->\nDestino")]
        with self.assertRaises(Recusa):
            self.preparar()
        self.git.issue.update(labels=[dict(name="agent:wayfinder")], parent_issue_url=None)
        self.git.comentarios = [comentario(1, "<!-- entrevista grilling 1 grilling -->\nPergunta")]
        with self.assertRaises(Recusa):
            self.preparar()

    def test_retomada_publica_sem_repetir_documentacao(self):
        self.evento_de(proposta())
        self.git.comentarios.append(comentario(2, "Rodada 1: sim"))
        dados = dict(proposta(), termos=["**Prazo**: dias"], adr=None)
        docs = dict(numero=7, mensagem="Documentar entrevista 7, rodada 2", base="base", glossario="")
        with patch.object(conduzir.documentos_rodada, "contexto", return_value=docs):
            self.evento_de(dados, comment=self.git.comentarios[-1])
        self.assertFalse(self.git.documentos)
        self.assertIn("Rodada 2", self.git.comentarios[-1]["body"])

    def test_documenta_apos_outro_commit(self):
        self.evento_de(proposta())
        self.git.comentarios.append(comentario(2, "Rodada 1: sim"))
        dados = dict(proposta(), termos=["**Prazo**: dias"], adr=None)
        docs = dict(numero=7, mensagem="Revisar glossário", base="base", glossario="", arvore="tree", ramo=None)
        with patch.object(conduzir.documentos_rodada, "contexto", return_value=docs):
            self.evento_de(dados, comment=self.git.comentarios[-1])
        self.assertIn("Prazo", self.git.documentos["GLOSSARY.md"])

    def test_paginas_ticket_e_fecho(self):
        self.evento_de(proposta(), label={"name": "agent:grilling"})
        self.evento_de(None, label={"name": "agent:grilling"})
        self.assertEqual(len(self.git.comentarios), 1)
        atual = rodada.ler(self.git.comentarios, 1, lambda _: True)
        ponte_rodada.sincronizar(
            atual, lambda *_: "sim", lambda t: self.git.pedir("POST", "issues/7/comments", {"body": t})
        )
        fim = dict(
            fase="final", decisoes=["Por envio"], depois=[], perguntas=[], termos=["**Envio**: pacote"], adr=None
        )
        self.evento_de(fim, comment=self.git.comentarios[-1])
        self.assertIn("Envio", self.git.documentos["GLOSSARY.md"])
        self.assertEqual(self.git.prs, [])
        self.fechar.assert_not_called()
        self.git.pedir("POST", "issues/7/comments", {"body": "Rodada 2: sim"})
        self.evento_de(None, comment=self.git.comentarios[-1])
        self.assertEqual(len(self.git.prs), 1)
        self.fechar.assert_called_once()
