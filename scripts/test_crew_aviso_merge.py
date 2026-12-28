from scripts.test_crew_vigia import VigiaCase, check, pr, verde_com_registro, verde_sem_registro


class AvisoDeMerge(VigiaCase):
    def setUp(self):
        super().setUp()
        self.add_worker()
        self.prs = [pr(checks=[check("Freios", "FAILURE")])]
        self.rodada()

    def test_revisao_nao_apaga_o_aviso_de_merge(self):
        for atual in (verde_com_registro(), verde_sem_registro(), verde_com_registro()):
            self.prs = [atual]
            self.rodada()
        self.assertEqual(self.kinds().count("pr_ready_merge"), 1)
        self.assertEqual(self.kinds().count("pr_ready_review"), 1)

    def test_recuperacao_entrega_o_primeiro_aviso_uma_vez(self):
        self.gh_quebrado = True
        self.rodada()
        self.rodada()
        self.gh_quebrado = False
        self.prs = [verde_com_registro()]
        self.rodada()
        self.rodada()
        self.assertEqual(self.kinds().count("pr_ready_merge"), 1)

    def test_atrasada_nao_pede_o_sim(self):
        self.prs = [dict(verde_com_registro(), mergeStateStatus="BEHIND")]
        self.rodada()
        self.assertNotIn("pr_ready_merge", self.kinds())
        self.assertIn("mergeStateStatus", self.modulo.CAMPOS)
        self.prs = [verde_com_registro()]
        self.rodada()
        self.assertEqual(self.kinds().count("pr_ready_merge"), 1)
