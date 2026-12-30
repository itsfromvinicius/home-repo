import json
import unittest
from itertools import product
from subprocess import CompletedProcess
from unittest.mock import patch

from scripts import crew
from scripts.test_crew_mesclar import SHA, OUTRO, check


class Instavel(unittest.TestCase):
    def setUp(self):
        self.fila = crew.module("crew_mesclar")
        self.ficha = dict(head=SHA, slug="itsfromvinicius/home-repo", pedida=crew.time.time())
        self.checks = [check(nome, "SUCCESS") for nome in ("Freios", "Registro da PR", "Auditoria de dependências")]
        self.checks.append(check("next-step", "CANCELLED"))
        self.pr = dict(
            state="OPEN",
            labels=[],
            isDraft=False,
            headRefOid=SHA,
            mergeStateStatus="UNSTABLE",
            statusCheckRollup=self.checks,
        )
        self.porta = self.enterContext(
            patch.object(crew.module("crew_chefes_portao"), "recusa_na_hora", return_value=None)
        )
        self.juntar = self.enterContext(patch.object(self.fila, "juntar", return_value="MESCLADA"))

    def rodar(self):
        recusa = self.fila.recusa_da_porta(self.ficha, self.pr)
        return self.fila.fim_do_pedido(self.ficha, self.pr, recusa)

    def test_so_next_step_cancelado_com_registros_repetidos(self):
        self.checks.append(check("Registro da PR", "SUCCESS", 2))
        self.assertEqual(self.rodar(), "MESCLADA")
        self.porta.assert_called_once_with(self.ficha)
        self.juntar.assert_called_once_with(self.ficha)

    def test_porta_ainda_pode_vetar(self):
        self.porta.return_value = "aguarde"
        self.assertEqual(self.rodar(), "NÃO mesclada: aguarde")
        self.juntar.assert_not_called()

    def test_cada_obrigatorio_precisa_de_sucesso_explicito(self):
        for atual in self.checks[:3]:
            outros = [c for c in self.checks if c is not atual]
            for conclusao in (None, "", "FAILURE", "SKIPPED", "CANCELLED", "NEUTRAL"):
                with self.subTest(nome=atual["name"], conclusao=conclusao):
                    self.pr["statusCheckRollup"] = (
                        outros if conclusao is None else [*outros, check(atual["name"], conclusao)]
                    )
                    self.assertIsNone(self.rodar())
        self.porta.assert_not_called()
        self.juntar.assert_not_called()

    def test_sucesso_sem_execucao_concluida_nao_basta(self):
        for mudanca in (dict(status="IN_PROGRESS"), dict(__typename="StatusContext")):
            with patch.dict(self.checks[0], mudanca):
                self.assertIsNone(self.rodar())
        self.juntar.assert_not_called()

    def test_sucesso_anterior_nao_cobre_execucao_pendente(self):
        self.checks.append(check("Freios", "", 2))
        self.assertIsNone(self.rodar())
        self.juntar.assert_not_called()

    def test_outro_head_rascunho_ou_estado_nao_entram(self):
        for alteracao in (
            dict(headRefOid=OUTRO),
            dict(isDraft=True),
            dict(mergeStateStatus="BLOCKED"),
            dict(statusCheckRollup=None),
        ):
            with patch.dict(self.pr, alteracao):
                self.rodar()
        self.ficha["slug"] = "outro/projeto"
        self.rodar()
        self.porta.assert_not_called()
        self.juntar.assert_not_called()


class Paradas(unittest.TestCase):
    def setUp(self):
        self.fila = crew.module("crew_mesclar")
        self.ficha = dict(head=SHA, slug="itsfromvinicius/home-repo", pedida=100, chefe="chief")
        self.pr = dict(
            state="OPEN",
            isDraft=False,
            headRefOid=SHA,
            statusCheckRollup=[
                check("Freios", "SUCCESS"),
                check("Registro da PR", "SUCCESS"),
                check("Auditoria de dependências", "SUCCESS"),
                check("next-step", "CANCELLED"),
            ],
        )
        self.mesclas = []
        self.enterContext(patch.object(self.fila, "gh", self.gh))
        self.tempo = self.enterContext(patch.object(crew.time, "time", return_value=101))

    def gh(self, ficha, *args):
        if args[0] == "merge":
            self.mesclas.append(args)
            self.pr["state"] = "MERGED"
        else:
            self.assertEqual(args[:2], ("view", "--json"))
            self.assertIn("labels", args[2].split(","))
        return CompletedProcess(args, 0, json.dumps(self.pr), "")

    def rodada(self):
        pr = self.fila.ler(self.ficha)
        recusa = self.fila.recusa_da_porta(self.ficha, pr)
        return self.fila.fim_do_pedido(self.ficha, pr, recusa)

    def test_espera_paradas_e_leitura_incompleta(self):
        impedimentos = ("agent:blocked", "needs-a-human", "agent:in-progress", "agent:review", "agent:implement", None)
        for estado, nome in product(("CLEAN", "UNSTABLE"), impedimentos):
            with self.subTest(estado=estado, nome=nome):
                self.pr.update(mergeStateStatus=estado, state="OPEN")
                self.pr.pop("labels", None)
                if nome:
                    self.pr["labels"] = [dict(name="outra"), dict(name=nome)]
                self.tempo.return_value = 101
                self.assertIsNone(self.rodada())
                self.tempo.return_value = 102 + self.fila.FALHA_SEGUNDOS
                self.assertIsNone(self.rodada())
                self.assertEqual(self.mesclas, [])
                self.tempo.return_value = 100 + self.fila.LIMITE_SEGUNDOS
                self.assertIn("NÃO mesclada", self.rodada())
                self.assertEqual(self.mesclas, [])

    def test_etiqueta_chegou_durante_a_conferencia(self):
        porta = crew.module("crew_chefes_portao")
        for estado in ("CLEAN", "UNSTABLE"):
            self.pr.update(mergeStateStatus=estado, state="OPEN", labels=[])
            with patch.object(
                porta,
                "recusa_na_hora",
                side_effect=lambda _: self.pr.update(
                    labels=[dict(name="agent:implement"), dict(name="agent:in-progress")]
                ),
            ):
                self.assertIsNone(self.rodada())
                self.assertEqual(self.mesclas, [])
            self.pr["labels"] = []
            self.assertEqual(self.rodada(), "MESCLADA")
            self.mesclas.clear()

    def test_sem_parada_mescla_so_o_sha_pedido(self):
        for estado in ("CLEAN", "UNSTABLE"):
            self.pr.update(mergeStateStatus=estado, state="OPEN", labels=[dict(name="agent:blocked")])
            self.assertIsNone(self.rodada())
            self.pr["labels"] = []
            self.assertEqual(self.rodada(), "MESCLADA")
            self.assertEqual(self.mesclas, [("merge", "--merge", "--match-head-commit", SHA)])
            self.mesclas.clear()
