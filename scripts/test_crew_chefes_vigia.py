from scripts.test_crew_chefes import ChefesCase


class VigiaSemWorker(ChefesCase):
    def setUp(self):
        super().setUp()
        for nome in ("pm-a", "home-x", "home-f"):
            self.crew.write_meta(dict(self.crew.read_meta(nome), closed=self.crew.now()))
        self.assertEqual(self.crew.workers(), [])

    def vigiar_onze_minutos(self):
        inicio = self.clock.now
        fim = self.watch(rounds=12, every=60)
        self.assertGreater(self.clock.now - inicio, 600)
        return fim

    def test_com_o_piloto_ligado_o_vigia_segue_depois_de_dez_minutos(self):
        self.ligar()
        self.assertEqual(self.vigiar_onze_minutos(), dict(ok=True, rounds=12))

    def test_com_o_piloto_desligado_o_vigia_para_depois_de_dez_minutos(self):
        self.ligar()
        self.rodar("chefes", self.chefes.desligar)
        self.assertEqual(self.vigiar_onze_minutos(), dict(ok=True, stopped="no open workers for 10 minutes"))
