import contextlib
import io
import re
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from scripts.fabrica import entrada, fila, passo, sombra
from scripts.fabrica.test_passo import HEAD, RAMO, REPO, GitHub, check, registro

RAIZ = Path(__file__).resolve().parents[2]
AGORA = datetime(2027, 1, 2, tzinfo=timezone.utc)
VELHO, NOVO = "2027-01-01T00:00:00Z", "2027-01-01T23:45:00Z"
SEGREDO = "TEXTO-PRIVADO-DO-TICKET"


def execucao(fluxo="agent-review.yml", status="completed", conclusion="success", **mudancas):
    base = {"path": f".github/workflows/{fluxo}", "status": status, "conclusion": conclusion}
    return base | {"head_sha": HEAD, "display_title": ""} | mudancas


def issue(numero, *marcas, updated_at=VELHO):
    return {
        "number": numero,
        "title": SEGREDO,
        "body": SEGREDO,
        "labels": [{"name": marca} for marca in marcas],
        "user": {"login": "dono", "id": 1},
        "updated_at": updated_at,
    }


class Falso(GitHub):
    def __init__(self):
        super().__init__()
        self.pr.update(updated_at=VELHO, title=SEGREDO)
        self.revisoes = []
        self.runs = []
        self.issues = []
        self.bloqueios = {}
        self.metodos = []
        self.head_depois = None
        self.lidas = 0

    def pedir(self, metodo, caminho, corpo=None):
        self.metodos.append(metodo)
        if caminho.startswith("actions/runs?branch="):
            return {"workflow_runs": self.runs}
        if caminho.startswith("actions/workflows/") and "branch=" not in caminho:
            fluxo = caminho.split("/")[2]
            return {"workflow_runs": [um for um in self.runs if um["path"].endswith(fluxo)]}
        return super().pedir(metodo, caminho, corpo)

    def prs_abertas(self):
        return [self.pr] if self.pr else []

    def todas(self, caminho):
        if caminho.endswith("dependencies/blocked_by"):
            return self.bloqueios.get(int(caminho.split("/")[1]), [])
        return super().todas(caminho)


class Caso(unittest.TestCase):
    def setUp(self):
        self.github = Falso()
        self.permissao = "admin"
        mocks = (
            mock.patch.object(entrada, "permissao_por_id", lambda repo, pessoa: self.permissao),
            mock.patch.object(
                fila,
                "issues_com",
                lambda cliente, marca: {i["number"]: i for i in self.github.issues if marca in fila.etiquetas(i)},
            ),
            mock.patch.object(passo, "veto_da_porta", lambda cru, repo: None),
        )
        for um in mocks:
            um.start()
            self.addCleanup(um.stop)

    def observar(self):
        return sombra.observar(self.github, AGORA)

    def uma(self):
        linhas = self.observar()
        self.assertEqual(1, len(linhas), linhas)
        return linhas[0]

    def saida(self):
        um = self.uma().saida
        return um.tipo, um.acao, um.motivo


class PullRequests(Caso):
    def test_evento_perdido_antes_da_revisao_propoe_revisar_sem_escrever(self):
        um = self.uma()
        self.assertEqual(("recuperar", "revisar"), (um.saida.tipo, um.saida.acao))
        self.assertEqual(("PR #12", HEAD[:12], "revisar"), (um.alvo, um.head, um.caminho))
        self.assertEqual({"GET"}, set(self.github.metodos))
        self.assertEqual([], self.github.refeitas)

    def test_a_mesma_parada_repete_a_mesma_chave(self):
        primeira = self.uma().chave
        self.assertTrue(primeira)
        self.assertEqual(primeira, self.uma().chave)

    def test_execucao_ativa_nao_duplica(self):
        for status in ("queued", "in_progress", "waiting", "pending"):
            with self.subTest(status=status):
                self.github.runs = [execucao(status=status, conclusion=None)]
                self.assertEqual(("esperar", None, "há execução ativa"), self.saida())

    def test_travas_param_antes_de_qualquer_proposta(self):
        for trava in ("agent:blocked", "needs-a-human"):
            with self.subTest(trava=trava):
                self.github.pr["labels"] = [{"name": "agent:loop"}, {"name": trava}]
                self.assertEqual(("esperar", None, "há trava explícita"), self.saida())

    def test_revisao_cancelada_ou_sem_parecer_vai_ao_chief(self):
        for conclusion in ("cancelled", "success", "failure"):
            with self.subTest(conclusion=conclusion):
                self.github.runs = [execucao(conclusion=conclusion)]
                self.assertEqual(("chief", None, "o revisor terminou sem parecer verificável"), self.saida())

    def test_revisao_pulada_ou_de_outro_head_ou_fluxo_nao_conta(self):
        for uma in (execucao(conclusion="skipped"), execucao(head_sha="c" * 40), execucao(fluxo="freios.yml")):
            with self.subTest(uma=uma):
                self.github.runs = [uma]
                self.assertEqual(("recuperar", "revisar"), self.saida()[:2])

    def test_etiqueta_de_revisao_sem_execucao(self):
        self.github.pr["labels"].append({"name": "agent:review"})
        self.assertEqual(("recuperar", "revisar"), self.saida()[:2])

    def test_etiqueta_de_conserto_sem_execucao_vai_ao_chief(self):
        self.github.pr["labels"].append({"name": "agent:implement"})
        self.assertEqual("chief", self.saida()[0])

    def test_evento_recente_espera_a_janela(self):
        self.github.pr["updated_at"] = NOVO
        self.assertEqual(("esperar", None, "houve evento há menos de 30 min"), self.saida())
        self.assertEqual("", self.uma().chave)

    def test_na_borda_da_janela_ja_propoe(self):
        self.github.pr["updated_at"] = "2027-01-01T23:30:00Z"
        self.assertEqual("recuperar", self.saida()[0])

    def test_recibo_clean_do_head_nao_pede_nada(self):
        self.github.revisoes = [registro(HEAD)]
        um = self.uma()
        self.assertEqual(
            ("nada", "este commit já tem parecer CLEAN", "juntar", ""),
            (um.saida.tipo, um.saida.motivo, um.caminho, um.chave),
        )

    def test_recibo_de_outro_head_nao_vale(self):
        self.github.revisoes = [registro("a" * 40)]
        self.assertEqual(("recuperar", "revisar"), self.saida()[:2])

    def test_achado_pede_conserto(self):
        self.github.revisoes = [registro(HEAD, achado="- Achado 1: x")]
        self.assertEqual(("recuperar", "corrigir", "o parecer deste commit pediu consertos"), self.saida())

    def test_check_vermelho_pede_conserto(self):
        self.github.checks = [check("Freios", "failure"), check("Auditoria de dependências")]
        self.assertEqual(("recuperar", "corrigir", "check vermelho neste commit"), self.saida())

    def test_registro_velho_pede_reexecucao(self):
        self.github.revisoes = [registro(HEAD)]
        self.github.checks[2] = check("Registro da PR", "failure")
        self.assertEqual(("recuperar", "reexecutar"), self.saida()[:2])

    def test_check_que_nunca_nasceu_vai_ao_chief(self):
        self.github.checks = []
        self.assertEqual("chief", self.saida()[0])

    def test_tres_voltas_vao_ao_chief(self):
        self.github.execucoes = {"agent-review.yml": ["success"] * 4, "agent-implement-pr.yml": []}
        self.assertEqual("chief", self.saida()[0])

    def test_caminho_reservado_nao_e_recuperado(self):
        self.github.arquivos = [{"filename": ".github/workflows/x.yml"}]
        self.assertEqual(("chief", None, "caminho reservado, o tratamento é manual"), self.saida())

    def test_conflito_fica_com_o_atualizador(self):
        self.github.pr["mergeable"] = False
        self.assertEqual(("esperar", None, "o conflito é do atualizador de branch"), self.saida())

    def test_mergeable_desconhecido_espera(self):
        self.github.pr["mergeable"] = None
        with mock.patch.object(passo.time, "sleep"):
            self.assertEqual(("esperar", None, "o GitHub ainda calcula os conflitos"), self.saida())

    def test_head_que_muda_na_leitura_espera(self):
        estado = passo.laco.Estado(frozenset(passo.laco.OCUPADA), {})
        with mock.patch.object(passo, "ler_estado", lambda cliente, numero: ("c" * 40, estado)):
            self.assertEqual(("esperar", None, "o head mudou durante a leitura"), self.saida())

    def test_quem_nao_tem_permissao_fica_fora(self):
        self.permissao = "read"
        self.assertEqual([], self.observar())

    def test_fora_do_laco_e_rascunho_ficam_fora(self):
        for campo, valor in (("labels", []), ("draft", True)):
            with self.subTest(campo=campo):
                antes, self.github.pr[campo] = self.github.pr[campo], valor
                self.assertEqual([], self.observar())
                self.github.pr[campo] = antes

    def test_falha_de_leitura_vira_linha_sem_o_erro(self):
        with mock.patch.object(passo, "ler_estado", side_effect=sombra.ErroDoGitHub(SEGREDO)):
            um = self.uma()
        self.assertEqual(("PR #12", "a leitura falhou"), (um.alvo, um.saida.motivo))
        self.assertNotIn(SEGREDO, sombra.relatorio([um]))


class Issues(Caso):
    def setUp(self):
        super().setUp()
        self.github.pr = None

    def test_dependencia_aberta_espera(self):
        self.github.issues = [issue(5, "agent:queued")]
        self.github.bloqueios = {5: [{"number": 3, "state": "open", "title": SEGREDO}]}
        self.assertEqual(("esperar", None, "depende de #3"), self.saida())

    def test_fila_sem_dependencia_fica_com_a_fila(self):
        self.github.issues = [issue(5, "agent:queued")]
        self.github.bloqueios = {5: [{"number": 3, "state": "closed"}]}
        um = self.uma()
        self.assertEqual(("nada", "fila"), (um.saida.tipo, um.caminho))

    def test_etapa_sem_execucao_vai_ao_chief_uma_vez(self):
        self.github.issues = [issue(5, "agent:in-progress", "agent:implement")]
        um = self.uma()
        self.assertEqual(("issue #5", "chief", "agent:implement,agent:in-progress"), (um.alvo, um.saida.tipo, um.etapa))

    def test_execucao_ativa_de_implement_ou_explore_nao_duplica(self):
        self.github.issues = [issue(5, "agent:in-progress")]
        for uma in (
            execucao("agent-implement.yml", "in_progress", None, display_title="Implementar issue #5"),
            execucao("agent-explore.yml", "queued", None, display_title=SEGREDO),
        ):
            with self.subTest(uma=uma["path"]):
                self.github.runs = [uma]
                self.assertEqual(("esperar", None, "há execução ativa"), self.saida())

    def test_execucao_encerrada_ou_de_outra_issue_nao_segura(self):
        self.github.issues = [issue(5, "agent:in-progress")]
        self.github.runs = [
            execucao("agent-implement.yml", display_title="Implementar issue #5"),
            execucao("agent-implement.yml", "in_progress", None, display_title="Implementar issue #55"),
        ]
        self.assertEqual("chief", self.saida()[0])

    def test_trava_e_evento_recente(self):
        self.github.issues = [issue(5, "agent:in-progress", "agent:blocked")]
        self.assertEqual("há trava explícita", self.saida()[2])
        self.github.issues = [issue(5, "agent:in-progress", updated_at=NOVO)]
        self.assertEqual("esperar", self.saida()[0])

    def test_issue_que_ja_tem_pr_nao_aparece_duas_vezes(self):
        self.github.pr = Falso().pr
        self.github.pr.update(updated_at=VELHO)
        self.assertEqual("agent/issue-7-99", RAMO)
        self.github.issues = [issue(7, "agent:in-progress")]
        self.assertEqual(["PR #12"], [um.alvo for um in self.observar()])

    def test_autor_sem_permissao_fica_fora(self):
        self.permissao = "read"
        self.github.issues = [issue(5, "agent:in-progress")]
        self.assertEqual([], self.observar())


class SomenteLeitura(unittest.TestCase):
    def test_cliente_recusa_escrever(self):
        cliente = sombra.SoLeitura({"GITHUB_REPOSITORY": REPO, "GITHUB_TOKEN": "x"})
        with mock.patch.object(sombra.Cliente, "pedir") as real:
            for metodo, corpo in (("POST", None), ("PATCH", None), ("DELETE", None), ("GET", {})):
                with self.subTest(metodo=metodo), self.assertRaises(RuntimeError):
                    cliente.pedir(metodo, "pulls/1", corpo)
            real.assert_not_called()
            cliente.pedir("GET", "pulls/1")
            real.assert_called_once_with("GET", "pulls/1")

    def test_pagina_as_prs(self):
        cliente = sombra.SoLeitura({"GITHUB_REPOSITORY": REPO, "GITHUB_TOKEN": "x"})
        with mock.patch.object(sombra.Cliente, "pedir", side_effect=[[1] * 100, [2]]):
            self.assertEqual(101, len(cliente.prs_abertas()))

    def test_comando_escreve_so_o_resumo(self):
        with tempfile.TemporaryDirectory() as pasta:
            alvo = Path(pasta) / "resumo.md"
            ambiente = {"GITHUB_REPOSITORY": REPO, "GITHUB_TOKEN": "x", "GITHUB_STEP_SUMMARY": str(alvo)}
            with mock.patch.object(sombra, "observar", lambda cliente, agora: []):
                with contextlib.redirect_stdout(io.StringIO()):
                    sombra.main(ambiente)
            self.assertIn("| nenhum |", alvo.read_text(encoding="utf-8"))

    def test_workflow_so_le_e_usa_um_job(self):
        arquivo = RAIZ / ".github/workflows/agent-recuperacao.yml"
        if not arquivo.exists():
            return
        texto = arquivo.read_text(encoding="utf-8")
        self.assertNotIn("write", texto)
        self.assertNotIn("secrets.", texto)
        self.assertNotIn("matrix", texto)
        self.assertNotRegex(texto, r"(?m)^  (pull_request|workflow_run|issues|push)")
        self.assertEqual(["observar"], re.findall(r"(?m)^  (\w+):\n    if:", texto))


if __name__ == "__main__":
    unittest.main()
