import unittest

from scripts.fabrica import laco


def check(nome, conclusao, quando="1", status="completed"):
    return {"name": nome, "status": status, "conclusion": conclusao, "started_at": quando}


class Checks(unittest.TestCase):
    def test_vale_o_mais_novo_de_cada_nome(self):
        lidos = laco.situacoes([check("Freios", "success", "2"), check("Freios", "cancelled", "1")])
        self.assertEqual(laco.VERDE, lidos["Freios"])
        self.assertEqual(laco.RODANDO, lidos["Registro da PR"])

    def test_situacao(self):
        self.assertEqual(laco.RODANDO, laco.situacao(check("x", None, status="in_progress")))
        self.assertEqual(laco.VERMELHO, laco.situacao(check("x", "failure")))
        for conclusao in ("cancelled", "timed_out", "skipped"):
            self.assertEqual(laco.PARADO, laco.situacao(check("x", conclusao)))

    def test_tetos(self):
        self.assertFalse(laco.sem_revisao(1, 1))
        self.assertTrue(laco.sem_revisao(2, 0))
        self.assertFalse(laco.sem_conserto(1, 0))
        self.assertTrue(laco.sem_conserto(1, 1))
