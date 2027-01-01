import unittest
from pathlib import Path

from scripts.fabrica import laco


def check(nome, conclusao, quando="1", status="completed"):
    return {"name": nome, "status": status, "conclusion": conclusao, "started_at": quando}


class Checks(unittest.TestCase):
    def test_vale_o_mais_novo_de_cada_nome(self):
        lidos = laco.situacoes([check("Freios", "success", "2"), check("Freios", "cancelled", "1")])
        self.assertEqual(laco.VERDE, lidos["Freios"])
        self.assertEqual(laco.RODANDO, lidos["Registro da PR"])

    def test_empate_de_horario_nao_desempata_pela_ordem_da_api(self):
        verde, vermelho = check("Freios", "success"), check("Freios", "failure")
        for runs in ([verde, vermelho], [vermelho, verde]):
            self.assertEqual(laco.PARADO, laco.ultimo(runs, "Freios"))

    def test_situacao(self):
        self.assertEqual(laco.RODANDO, laco.situacao(check("x", None, status="in_progress")))
        self.assertEqual(laco.VERMELHO, laco.situacao(check("x", "failure")))
        for conclusao in ("cancelled", "timed_out", "skipped"):
            self.assertEqual(laco.PARADO, laco.situacao(check("x", conclusao)))

    def test_tetos(self):
        com, sem = laco.Rodada("a", True), laco.Rodada("a", False)
        self.assertEqual([False, False, True, True], [laco.acabou([com] * vezes) for vezes in range(4)])
        self.assertEqual([False, False, False, True, True], [laco.acabou([sem] * vezes) for vezes in range(5)])
        self.assertEqual([False, True], [laco.acabou([com] * vezes + [sem] * 2) for vezes in (1, 2)])

    def rodada(self, fim, passos, **jobs):
        dados = dict(total_count=1, jobs=[dict(name="publish", steps=passos)]) | jobs
        return laco.publicou(dict(id=1, conclusion=fim), "agent-review.yml", lambda _: dados)

    def test_so_o_parecer_publicado_conta_e_na_duvida_conta(self):
        postou = dict(name="Post the verdict on the pull request", conclusion="success")
        self.assertTrue(self.rodada("success", []))
        self.assertTrue(self.rodada("failure", [postou, dict(name="Write the review record", conclusion="failure")]))
        outros = [dict(name=nome, conclusion="success") for nome in ("Checkout", "Push")]
        ruins = [dict(postou, conclusion=fim) for fim in ("failure", "timed_out")]
        for passos in ([], ruins, outros):
            self.assertFalse(self.rodada("failure", passos))
            self.assertFalse(self.rodada("cancelled", passos))
        self.assertFalse(self.rodada("failure", [], jobs=[dict(name="finish", steps=[postou])]))
        for total in (0, 2):
            self.assertTrue(self.rodada("failure", [], total_count=total))
        self.assertTrue(self.rodada("failure", [], jobs=None))

    def test_o_passo_que_publica_existe_no_fluxo(self):
        for fluxo, passo in laco.PUBLICA.items():
            texto = (Path(".github/workflows") / fluxo).read_text(encoding="utf-8")
            self.assertIn(f"\n      - name: {passo}\n", texto.partition("\n  publish:\n")[2])
