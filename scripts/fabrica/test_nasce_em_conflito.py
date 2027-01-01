import contextlib
import io
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.fabrica import atualiza_git as arvore
from scripts.fabrica import atualiza_pr as pr
from scripts.fabrica.apoio_atualiza_pr import AUTOMATICO, REPO, AtualizaLocal

FLUXO = Path(__file__).parents[2] / ".github/workflows/agent-implement.yml"
RAMO = "agent/issue-1-2"


class AntesDeAbrir(AtualizaLocal):
    def implementado(self, arquivo="pr.txt"):
        arvore.git("checkout", "-qb", "implementado", self.raiz)
        return self.commit(arquivo, "implementado")

    def subir(self, head):
        ambiente = dict(GH_REPO=REPO, BRANCH=RAMO, HEAD_SHA=head, BASE_REF="main", GH_TOKEN="sintetica")
        with (
            patch.dict(os.environ, ambiente),
            patch.object(arvore, "endereco", return_value=self.url),
            contextlib.redirect_stdout(io.StringIO()) as saida,
            contextlib.redirect_stderr(saida),
        ):
            arvore.main("publicar-ramo")
        return arvore.remoto(self.url, RAMO), saida.getvalue()

    def pais_de(self, commit):
        return arvore.git("show", "-s", "--format=%P", commit).split()

    def test_ramo_sobe_com_a_principal_juntada(self):
        head = self.implementado()
        base = self.principal()
        self.assertEqual(self.pais_de(self.subir(head)[0]), [head, base])

    def test_sem_novidade_na_principal_sobe_o_commit_do_agente(self):
        head = self.implementado()
        self.assertEqual(self.subir(head)[0], head)

    def test_conflito_sobe_o_commit_do_agente_para_o_atualizador(self):
        head = self.implementado("compartilhado.txt")
        self.principal("compartilhado.txt")
        enviado, saida = self.subir(head)
        self.assertEqual(enviado, head)
        self.assertIn("conflito", saida)

    def test_juncao_recusada_pelo_servidor_nao_perde_a_entrega(self):
        head = self.implementado()
        self.principal()
        gancho = Path(self.url) / "hooks/pre-receive"
        gancho.write_text(
            '#!/bin/sh\nread -r antes novo ref\n! git rev-parse -q --verify "$novo^2" >/dev/null\n', encoding="utf-8"
        )
        gancho.chmod(0o700)
        self.assertEqual(self.subir(head)[0], head)

    def test_principal_ilegivel_nao_perde_a_entrega(self):
        head = self.implementado()
        arvore.git("push", self.url, ":refs/heads/main")
        self.assertEqual(self.subir(head)[0], head)

    def test_fluxo_sobe_o_ramo_por_esta_entrada(self):
        texto = FLUXO.read_text(encoding="utf-8")
        passo = texto[texto.index("- name: Push\n") : texto.index("- name: Open the pull request")]
        self.assertIn("python3 -m scripts.fabrica.atualiza_git publicar-ramo", passo)
        self.assertIn("BASE_REF: ${{ github.event.repository.default_branch }}", passo)


class PrDeWorkerQueNasceEmConflito(AtualizaLocal):
    def test_e_atualizada_na_hora_e_a_revisao_e_pedida_sozinha(self):
        head = self.abrir(1, "compartilhado.txt", data="2026-12-28T11:59:00+00:00", estado="DIRTY")
        base = self.principal("compartilhado.txt")
        self.rodada()
        despachos = [c.args[-1] for c in self.gh.call_args_list if c.args[:2] == ("workflow", "run")]
        self.assertEqual(despachos, ["pr=1"])
        self.assertEqual(pr.selecionar(self.cliente, 1, AUTOMATICO)["conflito"], "true")
        arvore.git("checkout", "-q", "ramo-1")
        arvore.rodar("merge", "--no-edit", base)
        novo = self.commit("compartilhado.txt", "resolução")
        self.publicar_resolucao(head, base, novo).assert_called_once_with(enviado="true")
        self.cliente.prs[1]["head"]["sha"] = novo
        self.gh.reset_mock()
        pr.pedir_revisao(self.cliente, 1, "ramo-1", novo)
        self.gh.assert_called_once_with("pr", "edit", "1", "--add-label", "agent:review")


if __name__ == "__main__":
    unittest.main()
