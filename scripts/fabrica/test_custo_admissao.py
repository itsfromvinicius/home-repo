import itertools
import subprocess
import unittest
from unittest.mock import Mock, patch

from scripts.fabrica import cota_etapa, entrada, fila, laco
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
            patch.object(entrada, "protegida", return_value=False),
            patch.object(entrada, "nomes_do_git", return_value=[]),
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


class Limites(unittest.TestCase):
    def setUp(self):
        self.env = dict(FABRICA_TETO="3", FABRICA_FILA="ligada", FILA_PAT="teste", BASE_REF="main")
        self.enterContext(patch.object(entrada, "gh", side_effect=self.api))
        self.enterContext(patch.object(entrada, "fluxos_da_casa", return_value=["agent-implement.yml"]))
        self.enterContext(patch.object(entrada, "duplicada", return_value=None))
        self.enterContext(patch.object(entrada, "falta_no_achado", return_value=None))
        self.enterContext(patch.object(entrada, "permissao_por_id", return_value="write"))
        self.runs = []

    def api(self, rota, *_):
        if "workflows/" in rota:
            return [dict(workflow_runs=self.runs)]
        numero = int(rota.split("/")[-2])
        return dict(jobs=[dict(name="implement", conclusion="success" if numero else "skipped")])

    def carregar(self, usadas, ligada):
        self.runs = [dict(id=i, conclusion="success") for i in range(1, usadas + 1)]
        if ligada:
            self.runs.insert(0, dict(id=0, conclusion="success"))
        self.assertEqual(entrada.execucoes_de_hoje(casos.REPO, ligada), usadas)

    def test_admissao_real_com_e_sem_reserva_no_limite(self):
        for ligada, pedido, usadas in itertools.product((True, False), ("agent:implement", "agent:explore"), (2, 3, 4)):
            with self.subTest(ligada=ligada, pedido=pedido, usadas=usadas):
                self.carregar(usadas, ligada)
                self.env["FABRICA_FILA"] = "ligada" if ligada else "desligada"
                evento = dict(action="labeled", issue=casos.ISSUE, label=dict(name=pedido), sender=casos.DONO)
                saida = casos.Entrada().resposta_de_liberar(evento, **self.env)
                reserva = ligada and pedido == "agent:implement"
                self.assertEqual(saida == "liberado=sim\n", usadas + reserva <= 3)

    def test_promocao_preserva_as_vagas_e_a_cota_da_etapa(self):
        with (
            patch.object(fila, "Cliente"),
            patch.object(fila, "issues_com", return_value={}),
            patch.object(fila, "prs_abertas", return_value=[]),
            patch.object(fila, "pedidos", return_value=[7]),
            patch.object(fila.achado, "descartar", return_value=[7]),
            patch.object(fila, "livres", return_value=set()) as livres,
            patch.object(fila, "reconciliar"),
        ):
            for usadas in (2, 3, 4):
                self.carregar(usadas, True)
                fila.main(self.env, "promover")
                self.assertEqual(livres.call_args.args[2], max(0, 3 - usadas))
        with (
            patch.object(cota_etapa, "Cliente"),
            patch.object(fila, "issues_com", return_value={7: {}}),
            patch.object(cota_etapa.subprocess, "check_output", return_value=b"1"),
            patch.object(cota_etapa, "selecionar", return_value=[7]),
            patch.object(cota_etapa, "retomar") as retomar,
        ):
            for usadas in (2, 3, 4):
                self.carregar(usadas, True)
                retomar.reset_mock()
                cota_etapa.promover(self.env)
                self.assertEqual(retomar.called, usadas < 3)

    def test_sem_fila_por_padrao_conta_implementacao_sem_reserva(self):
        self.carregar(2, True)
        self.assertEqual(entrada.execucoes_de_hoje(casos.REPO), 3)


class Leituras(unittest.TestCase):
    def test_id_da_api_maior_nao_autoriza(self):
        with patch.object(entrada, "gh", return_value=dict(permission="admin", user=dict(id=2))):
            self.assertFalse(entrada.permissao_confirmada(casos.REPO, casos.DONO))

    def test_incompleta_conta_sem_consultar_jobs(self):
        ler = Mock()
        for run in (dict(id=1, conclusion=None), dict(conclusion="success")):
            self.assertTrue(entrada.contou(run, "agent-review.yml", ler))
        ler.assert_not_called()

    def test_so_o_job_exato_pulado_e_a_pagina_completa_descontam(self):
        run = dict(id=3, conclusion="success")
        jobs = [
            dict(name=n, conclusion="skipped" if n == "review" else "success")
            for n in ("liberar", "review", "verificar")
        ]
        for extra, conta in (({}, False), (dict(total_count=3), False), (dict(total_count=4), True)):
            ler = Mock(return_value=dict(jobs=jobs, **extra))
            self.assertEqual(entrada.contou(run, "agent-review.yml", ler), conta)

    def test_erro_de_outro_executavel_nao_e_falha_do_git(self):
        erro = subprocess.CalledProcessError(1, ["ssh", "git"])
        with (
            patch.object(entrada, "conferir_lista", side_effect=erro),
            self.assertRaises(subprocess.CalledProcessError),
        ):
            entrada.revisao_manual(casos.REPO, dict(number=7), "agent:review")
