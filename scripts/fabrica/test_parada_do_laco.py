import unittest

from scripts.fabrica.atualiza_pr import impedimento
from scripts.fabrica.test_passo import HEAD, REPO, GitHub


class Parada(unittest.TestCase):
    def test_conflito_recuperavel_nao_atualiza_apos_bloqueio(self):
        detalhe = {"headRefOid": HEAD, "mergeStateStatus": "DIRTY"}
        pr = GitHub().pr
        self.assertIsNone(impedimento(pr, detalhe, "main", REPO))
        for nome in ("do-not-merge", "needs-a-human"):
            pr["labels"] = [{"name": nome}]
            self.assertIsNotNone(impedimento(pr, detalhe, "main", REPO))
