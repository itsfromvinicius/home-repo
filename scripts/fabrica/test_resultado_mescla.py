import unittest
from unittest import mock

from scripts.fabrica import resultado_mescla

from scripts.fabrica import test_passo as base


class Resultado(unittest.TestCase):
    def setUp(self):
        self.caso = base.Cenario()
        self.caso.setUp()
        self.pr = self.caso.github.pr

    def integrar(self, eventos):
        def merge(*args):
            self.pr.update(state="closed", merged=True, merge_commit_sha="abc")
            return base.Cenario.gh(self.caso, *args)

        self.caso.gh = merge
        todas = self.caso.github.todas
        self.caso.github.todas = lambda caminho: eventos if caminho == "issues/7/events" else todas(caminho)
        dito = self.caso.rodar()
        self.caso.rodar()
        self.assertEqual(1, len(self.caso.feitos))
        return dito

    def test_concorrente_armou_antes_da_resposta(self):
        def disputa(*args):
            self.pr["auto_merge"] = {"merge_method": "merge"}
            self.caso.recusa = (1, "already enabled")
            return base.Cenario.gh(self.caso, *args)

        self.caso.gh = disputa
        self.caso.rodar()
        self.caso.rodar()
        self.assertEqual(["merge"], [acao[1] for acao in self.caso.feitos])

    def test_fechamento_posterior_sem_nova_mescla(self):
        self.assertIn("integração não confirmada", self.caso.rodar())
        self.pr.update(state="closed", merged=True, merge_commit_sha="abc")
        eventos = [[], [{"event": "closed", "commit_id": "abc"}]]
        with (
            mock.patch.object(self.caso.github, "todas", side_effect=eventos),
            mock.patch.object(resultado_mescla.time, "sleep"),
        ):
            dito = resultado_mescla.confirmar(self.caso.github, {"pull_request": self.pr})
        self.assertIn("issue #7 fechada por esse commit", dito)
        self.assertEqual(1, len(self.caso.feitos))

    def test_evento_de_outro_head(self):
        antes = {**self.pr, "head": {**self.pr["head"], "sha": base.VELHO}}
        self.assertIn(
            "PR mudou",
            resultado_mescla.confirmar(self.caso.github, {"pull_request": antes}),
        )

    def test_integral(self):
        dito = self.integrar([{"event": "closed", "commit_id": "abc"}])
        self.assertIn("integrada em abc; issue #7 fechada por esse commit", dito)

    def test_reaberta(self):
        dito = self.integrar([{"event": "closed", "commit_id": "abc"}, {"event": "reopened"}])
        self.assertIn("fechamento da issue #7 não confirmado", dito)

    def test_parcial(self):
        self.pr["body"] = base.CORPO.replace("Closes", "Refs").replace("integral", "parcial")
        self.assertIn("sem fechamento solicitado", self.integrar([]))

    def test_closes_velho(self):
        self.pr["body"] = base.CORPO.replace("integral " + base.HEAD, "integral " + base.VELHO)
        self.caso.rodar()
        self.caso.parou("Closes sem entrega integral")

    def test_veto_tardio(self):
        labels = [*self.pr["labels"], {"name": "needs-a-human"}]
        self.caso.rodar_com_edicao_tardia(3, body=base.CORPO, labels=labels)
        self.assertEqual([], self.caso.feitos)

    def test_ja_armada(self):
        self.caso.rodar_com_edicao_tardia(3, body=base.CORPO, auto_merge={"merge_method": "merge"})
        self.assertEqual([], self.caso.feitos)

    def test_head_tardio(self):
        head = {**self.pr["head"], "sha": base.VELHO}
        self.caso.rodar_com_edicao_tardia(3, body=base.CORPO, head=head)
        self.assertEqual([], self.caso.feitos)
