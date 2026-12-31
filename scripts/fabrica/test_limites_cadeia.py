import os
import runpy
import unittest
from itertools import chain, repeat
from pathlib import Path
from unittest.mock import patch

from scripts.fabrica import cadeia, divisao
from scripts.fabrica.test_cadeia import API, BOT, EVENTO, MAPA, Rede
from scripts.fabrica.test_divisao import COMENTARIOS, DONO, FILHAS, PAI


class Limites(unittest.TestCase):
    def setUp(self):
        self.api = Rede()
        self.r = self.api.recursos
        self.api.concluir(3)
        self.api.concluir(4)
        self.pausa = self.enterContext(patch.object(cadeia.time, "sleep"))

    def test_prazo_antes_da_pausa_depois_da_releitura_e_apos_a_pr(self):
        for tempos, esperas, consultas, confirma in (
            ([10, 69], 0, 1, False),
            ([10, 70], 0, 1, False),
            ([10, 68, 70], 1, 1, False),
            ([10, 68, 71], 1, 1, False),
            ([10, 68, 69, 70], 1, 2, False),
            ([10, 68, 69, 69], 1, 2, True),
        ):
            self.pausa.reset_mock()
            self.r["pulls/13"]["merged_at"] = None
            self.api.trocar_depois("pulls/13", lambda r: r["pulls/13"].update(merged_at=EVENTO))
            with (
                self.subTest(tempos=tempos),
                patch.object(cadeia.time, "monotonic", side_effect=chain(tempos, repeat(tempos[-1]))),
                patch.object(self.api, "graphql", wraps=self.api.graphql) as historico,
            ):
                self.assertEqual(bool(cadeia.entrega(self.api, self.r["issues/3"])), confirma)
                self.assertEqual(self.pausa.call_count, esperas)
                self.assertEqual(historico.call_count, consultas)

    def test_data_mais_antiga_na_releitura_interrompe_a_espera(self):
        tarefa = self.r["issues/3"]
        self.pausa.side_effect = lambda _: tarefa.update(closed_at="2026-12-29T12:00:00Z")
        self.r["pulls/13"]["merged_at"] = None
        self.assertIsNone(cadeia.entrega(self.api, tarefa.copy()))
        self.pausa.assert_called_once_with(1)

    def test_so_concluida_pode_comprovar_ou_aguardar_entrega(self):
        for estado, motivo in (("open", "completed"), ("closed", None), ("closed", "not_planned")):
            tarefa = dict(self.r["issues/3"], state=estado, state_reason=motivo)
            self.assertIsNone(divisao.prova_da_pr(self.api, tarefa))
            self.assertIsNone(cadeia.entrega(self.api, tarefa))
        self.pausa.assert_not_called()

    def test_numero_e_base_da_pr_conferem_com_o_fechamento(self):
        pr = self.r["pulls/13"]
        for numero, base in ((12, "main"), (14, "main"), (13, "dev"), (13, "release")):
            pr["number"] = numero
            pr["base"]["ref"] = base
            self.assertIsNone(divisao.prova_da_pr(self.api, self.r["issues/3"]))

    def test_lista_repetida_maior_ou_com_outro_pai(self):
        primeira, segunda = self.r[FILHAS]
        for total, filhas in (
            (2, [primeira, primeira]),
            (1, [primeira, segunda]),
            (2, [primeira, dict(segunda, parent_issue_url=f"{API}/issues/1")]),
            (2, [primeira, dict(segunda, parent_issue_url=f"{API}/issues/9")]),
        ):
            self.r[PAI]["sub_issues_summary"]["total"] = total
            self.r[FILHAS] = filhas
            self.r["issues/4"] = filhas[-1]
            with self.assertRaises(RuntimeError):
                cadeia.reconciliar(self.api, 3)
            self.assertFalse(self.api.efeitos)

    def test_mapa_exige_etiqueta_exata_e_uma_unica_spec(self):
        self.r[MAPA]["labels"] = [dict(name="wayfinder:task")]
        cadeia.reconciliar(self.api, 3)
        self.assertFalse(self.api.efeitos)
        self.r[MAPA]["labels"] = [dict(name="wayfinder:map")]
        spec = self.r[PAI]
        self.r["issues/8"] = dict(spec, number=8)
        self.r[MAPA + "/sub_issues"].append(self.r["issues/8"])
        self.r[MAPA]["sub_issues_summary"]["total"] = 2
        cadeia.reconciliar(self.api, 3)
        self.assertFalse(self.api.efeitos)
        spec["body"] = self.r["issues/8"]["body"] = "Sem marca"
        cadeia.reconciliar(self.api, 3)
        self.assertFalse(self.api.efeitos)

    def test_spec_muda_durante_a_consulta_da_pr(self):
        self.api.trocar_depois("pulls/14", lambda r: r[PAI].update(title="Outra versão"))
        with self.assertRaises(RuntimeError):
            cadeia.reconciliar(self.api, 3)
        self.assertFalse(self.api.efeitos)

    def test_quatro_escritas_encerram_o_ciclo_mesmo_se_chegar_outro_evento(self):
        def mudar(rota):
            dados = ler(rota)
            if rota == MAPA + "/events" and dados:
                self.r["issues/3"].update(state="open", closed_at=None, state_reason="reopened")
            return dados

        ler = self.api.todas
        with patch.object(self.api, "todas", mudar):
            cadeia.reconciliar(self.api, 3)
        self.assertEqual(len(self.api.efeitos), 4)
        cadeia.reconciliar(self.api, 3)
        self.assertEqual(self.r[MAPA]["state"], "open")

    def test_so_o_job_de_reconciliacao_exige_a_nova_opcao(self):
        pasta = Path(__file__).resolve().parents[2] / ".github/workflows"
        fluxo = (pasta / "fechar-cadeia.yml").read_text(encoding="utf-8")
        self.assertIn("  issues:\n    types: [closed, reopened]\n", fluxo)
        self.assertIn(
            "  conferir:\n    if: vars.FABRICA_AGENTES == 'ligada' && vars.FABRICA_DIVISAO == 'ligada' "
            "&& vars.FABRICA_CADEIA == 'ligada' && github.ref_name == github.event.repository.default_branch\n",
            fluxo,
        )
        self.assertIn("          FABRICA_CADEIA: ${{ vars.FABRICA_CADEIA }}\n", fluxo)
        for nome in ("agent-spec.yml", "agent-tickets.yml"):
            self.assertNotIn("FABRICA_CADEIA", (pasta / nome).read_text(encoding="utf-8"))

    def test_interruptores_antigos_nao_autorizam_fechamento_nem_reabertura(self):
        ambiente = dict(ISSUE_NUMBER="3", FABRICA_AGENTES="ligada", FABRICA_DIVISAO="ligada")
        with patch.dict(os.environ, ambiente, clear=True), patch("scripts.freios.github_api.Cliente") as cliente:
            cliente.return_value = self.api
            for valor in (None, "", "desligada", "sim", "LIGADA"):
                opcao = {} if valor is None else {"FABRICA_CADEIA": valor}
                with self.subTest(valor=valor), patch.dict(os.environ, opcao):
                    runpy.run_path(cadeia.__file__, run_name="__main__")
                    cliente.assert_not_called()
                    self.assertFalse(self.api.efeitos)
            os.environ["FABRICA_CADEIA"] = "ligada"
            runpy.run_path(cadeia.__file__, run_name="__main__")
            self.assertEqual([self.r[i]["state"] for i in (PAI, MAPA)], ["closed", "closed"])
            self.r["issues/3"].update(state="open", state_reason="reopened", closed_at=None)
            self.api.efeitos.clear()
            del os.environ["FABRICA_CADEIA"]
            runpy.run_path(cadeia.__file__, run_name="__main__")
            self.assertFalse(self.api.efeitos)
            os.environ["FABRICA_CADEIA"] = "ligada"
            runpy.run_path(cadeia.__file__, run_name="__main__")
            self.assertEqual([self.r[i]["state"] for i in (PAI, MAPA)], ["open", "open"])

    def test_cli_so_reconcilia_na_execucao_direta(self):
        with (
            patch.dict(os.environ, ISSUE_NUMBER="3", FABRICA_CADEIA="ligada"),
            patch("scripts.freios.github_api.Cliente", return_value=self.api),
        ):
            runpy.run_path(cadeia.__file__, run_name="__consulta__")
            runpy.run_path(cadeia.__file__, run_name=cadeia.__name__)
            self.assertFalse(self.api.efeitos)
            runpy.run_path(cadeia.__file__, run_name="__main__")
            self.assertEqual(self.r[MAPA]["state"], "closed")


class Recibos(unittest.TestCase):
    def setUp(self):
        self.api = Rede()
        self.r = self.api.recursos
        self.api.concluir(3)
        self.api.concluir(4)
        cadeia.reconciliar(self.api, 3)
        self.api.efeitos.clear()
        self.spec = self.r[PAI]
        self.prova = self.r[COMENTARIOS][-1]

    def test_nao_aceita_contagem_atrasada_nem_dois_recibos(self):
        self.r["issues/3"].update(state="open", closed_at=None, state_reason="reopened")
        extra = dict(self.prova, id=900, user=DONO)
        self.r[COMENTARIOS].append(extra)
        with self.assertRaises(RuntimeError):
            cadeia.reconciliar(self.api, 3)
        self.spec["comments"] += 1
        extra["user"] = BOT
        with self.assertRaises(RuntimeError):
            cadeia.reconciliar(self.api, 3)
        self.assertFalse(self.api.efeitos)

    def test_recibo_alterado_impede_fechar_mapa(self):
        self.r[MAPA].update(state="open", closed_at=None, closed_by=None, state_reason="reopened")
        self.r[MAPA + "/events"].append(dict(event="reopened", actor=BOT))
        corpo = self.prova["body"]
        for outro in (corpo + "\nOutra linha", corpo[:-1]):
            self.prova["body"] = outro
            cadeia.reconciliar(self.api, 3)
            self.assertFalse(self.api.efeitos)

    def test_corrige_o_mesmo_recibo_antes_de_fechar_de_novo(self):
        corpo = self.prova["body"]
        for outro in (corpo[:-1], corpo + "!"):
            self.r["issues/3"].update(state="open", state_reason="reopened", closed_at=None)
            cadeia.reconciliar(self.api, 3)
            self.prova["body"] = outro
            self.api.concluir(3)
            self.api.efeitos.clear()
            cadeia.reconciliar(self.api, 3)
            self.assertEqual(self.api.efeitos[0], ("PATCH", f"issues/comments/{self.prova['id']}", {"body": corpo}))
            self.assertEqual(self.r[MAPA]["state"], "closed")

    def test_nao_precisa_do_recibo_da_spec_ja_aberta_para_reabrir_mapa(self):
        self.r["issues/3"].update(state="open", closed_at=None, state_reason="reopened")
        self.spec.update(state="open", state_reason="reopened", closed_at=None, closed_by=None)
        self.r[COMENTARIOS].pop()
        cadeia.reconciliar(self.api, 3)
        self.assertEqual(self.r[MAPA]["state"], "open")

    def test_nao_reabre_cancelamento_ou_fechamento_sem_motivo(self):
        self.r["issues/3"].update(state="open", state_reason="reopened", closed_at=None)
        for motivo in ("not_planned", None):
            self.spec["state_reason"] = motivo
            cadeia.reconciliar(self.api, 3)
            self.assertEqual(self.spec["state"], "closed")
        self.assertEqual(self.r[MAPA]["state"], "open")

    def test_autor_e_evento_precisam_bater_mesmo_com_data_igual(self):
        self.r["issues/3"].update(state="open", state_reason="reopened", closed_at=None)
        evento = self.r[PAI + "/events"][-1]
        for autor, ator, acao in ((DONO, BOT, "closed"), (BOT, DONO, "closed"), (BOT, BOT, "reopened")):
            self.spec.update(closed_by=autor)
            evento.update(actor=ator, event=acao)
            with self.assertRaises(cadeia.Desatualizada):
                cadeia.reconciliar(self.api, 3)
            self.assertFalse(self.api.efeitos)

    def test_reabertura_ainda_sem_evento_coerente_nao_fecha(self):
        self.spec.update(state="open", state_reason="reopened", closed_by=None, closed_at=None)
        self.r[MAPA].update(state="open", state_reason="reopened", closed_by=None, closed_at=None)
        for eventos in ([], [dict(event="closed", actor=BOT)], [dict(event="reopened", actor=None)]):
            self.r[PAI + "/events"] = eventos
            with self.assertRaises(cadeia.Desatualizada):
                cadeia.reconciliar(self.api, 3)
            self.assertFalse(self.api.efeitos)

    def test_confirmacao_exige_id_texto_e_autoria_da_escrita(self):
        numero, corpo = self.prova["id"], self.prova["body"]
        passo = "POST", COMENTARIOS, {"body": corpo}
        for mudanca in (
            dict(id=numero - 1),
            dict(id=numero + 1),
            dict(body=corpo[:-1]),
            dict(body=corpo + "!"),
            dict(user=DONO),
        ):
            self.r[f"issues/comments/{numero}"] = dict(self.prova, **mudanca)
            with self.assertRaises(RuntimeError):
                cadeia.confirmar(self.api, passo, self.prova)

    def test_confirma_so_o_estado_pedido_em_ate_duas_leituras(self):
        fechar = "PATCH", PAI, {"state": "closed", "state_reason": "completed"}
        reabrir = "PATCH", PAI, {"state": "open", "state_reason": "reopened"}
        with patch.object(self.api, "pedir", wraps=self.api.pedir) as ler:
            self.assertRaises(RuntimeError, cadeia.confirmar, self.api, reabrir, {})
            self.assertEqual(ler.call_count, 2)
        self.spec.update(state="open", closed_by=None, closed_at=None, state_reason="reopened")
        evento = self.r[PAI + "/events"][-1]
        evento["event"] = "reopened"
        self.assertRaises(RuntimeError, cadeia.confirmar, self.api, fechar, {})
        for motivo, ator in ((None, BOT), ("completed", BOT), ("reopened", DONO)):
            self.spec["state_reason"] = motivo
            evento["actor"] = ator
            self.assertRaises(RuntimeError, cadeia.confirmar, self.api, reabrir, {})
