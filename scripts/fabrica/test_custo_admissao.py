import itertools
import unittest
from unittest.mock import Mock, patch

from scripts.fabrica import entrada, laco
from scripts.fabrica import test_entrada as casos


class Custo(unittest.TestCase):
    def setUp(self):
        self.runs = []
        self.gastos = ()
        self.jobs = 0
        self.enterContext(patch.object(entrada, "gh", side_effect=self.gh))

    def gh(self, rota, *_):
        if "workflows/" in rota:
            return [dict(workflow_runs=self.runs if "agent-review.yml" in rota else [])]
        self.jobs += 1
        gasto = self.gastos[int(rota.split("/")[-2]) - 1]
        return dict(jobs=[dict(name="review", conclusion="success" if gasto else "skipped")])

    def dia(self, gastos):
        self.jobs = 0
        self.gastos = gastos
        revisao = {"path": ".github/workflows/agent-review.yml", "conclusion": "success"}
        self.runs = [dict(revisao, id=numero) for numero in range(1, len(gastos) + 1)]

    def test_liberar_com_80_revisoes_e_teto_alto_ou_invalido(self):
        pr = dict(
            number=9,
            state="open",
            user=casos.DONO,
            base=dict(ref="main"),
            head=dict(sha="a", repo=dict(full_name=casos.REPO)),
        )
        evento = dict(
            action="labeled",
            label=dict(name="agent:review"),
            pull_request=pr,
            sender=casos.DONO,
            repository=dict(default_branch="main"),
        )
        with (
            patch.object(entrada, "permissao_confirmada", return_value="admin"),
            patch.object(entrada, "revisao_manual", return_value=None),
            patch.object(entrada, "revisada", return_value=False),
        ):
            for teto, saida, leituras in (("999", "sim", 0), ("inválido", "", 21)):
                self.dia([True] * 80)
                self.assertEqual(casos.Entrada().resposta_de_liberar(evento, FABRICA_TETO=teto), f"liberado={saida}\n")
                self.assertEqual(self.jobs, leituras)

    def test_para_quando_ja_decidiu(self):
        for gasto, teto, esperado in ((True, 999, 0), (True, 20, 21), (False, 79, 1), (True, 80, 0)):
            self.dia([gasto] * 80)
            usadas = entrada.execucoes_de_hoje("org/r", False, teto + 1)
            self.assertEqual(usadas > teto, sum(self.gastos) > teto)
            self.assertEqual(self.jobs, esperado)

    def test_igual_a_conta_exata_para_admissao_etapa_e_vagas_da_fila(self):
        for gastos in itertools.product((False, True), repeat=4):
            self.dia(gastos)
            for teto in range(7):
                for vagas in range(1, 4):
                    usadas = entrada.execucoes_de_hoje("org/r", True, teto, vagas)
                    self.assertEqual(min(vagas, max(0, teto - usadas)), min(vagas, max(0, teto - sum(gastos))))

    def test_por_pr_nao_detalha_o_lote_inteiro_depois_do_teto(self):
        self.dia([True] * 80)
        cliente = Mock()
        cliente.pedir.side_effect = lambda _, rota: (
            dict(workflow_runs=self.runs) if "workflows/" in rota else self.gh(rota)
        )
        motivo = entrada.teto_da_pr(cliente, dict(head=dict(ref="r")), "agent:review", "0")
        self.assertIn("teto", motivo)
        self.assertLessEqual(self.jobs, 2 * laco.VOLTAS)
