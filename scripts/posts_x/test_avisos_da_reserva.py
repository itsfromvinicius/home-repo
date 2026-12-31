import json
from datetime import timedelta
from unittest.mock import patch

from scripts.posts_x import api, marcas_do_robo, publicar, robo_pc, toque
from scripts.posts_x.test_caminhos_e_checks import DoApp
from scripts.posts_x.test_conferencia_ideia import EXTREMOS
from scripts.posts_x.test_robo_pelo_app import ComRobo, anotar_na_barra


class AvisosDoRobo(ComRobo):
    def test_horario_marcado_ou_aviso_de_mudanca_sem_nota_e_com_nota(self):
        self.marcar_robo()
        selo = self.dados()["selo"]
        self.assertIsNone(robo_pc.da_tela(self.pasta, "a", selo))
        self.assertFalse(robo_pc.agenda(self.pasta, "a", selo)["segura"])
        for outro in EXTREMOS:
            self.assertIsNone(robo_pc.agenda(self.pasta, "a", outro))
            aviso = robo_pc.da_tela(self.pasta, "a", outro)
            self.assertIsNotNone(aviso)
            self.assertEqual(aviso["estado"], "nao_saiu")
            self.assertIn("mudou", aviso["frase"])
        anotar_na_barra(self.pasta, "Wait")
        for visto in (selo, *EXTREMOS):
            self.assertIsNone(robo_pc.da_tela(self.pasta, "a", visto))
            agenda = robo_pc.agenda(self.pasta, "a", visto)
            self.assertTrue(agenda["segura"])
            self.assertEqual(agenda["hora"], "12:00")

    def test_so_a_falha_de_outra_versao_some_e_nota_nova_preserva_o_aviso(self):
        self.marcar_robo()
        selo = self.dados()["selo"]
        for fase in ("saiu", "duvida", "nao_saiu"):
            robo_pc._anotar(self.pasta, "a", fase=fase, motivo="offline")
            self.assertEqual(robo_pc.da_tela(self.pasta, "a", selo)["estado"], fase)
            for outro in EXTREMOS:
                aviso = robo_pc.da_tela(self.pasta, "a", outro)
                if fase == "nao_saiu":
                    self.assertIsNone(aviso)
                else:
                    self.assertIsNotNone(aviso, fase)
                    self.assertEqual(aviso["estado"], fase)
        anotar_na_barra(self.pasta, "Wait")
        for visto in (selo, *EXTREMOS):
            self.assertIn("offline", robo_pc.da_tela(self.pasta, "a", visto)["frase"])


class SemRelogio(DoApp):
    def tentar(self, duvida):
        def aguardar(*_):
            if duvida:
                ficha = {"b": {"fase": "duvida", "motivo": "offline"}}
                (self.pasta / marcas_do_robo.ESTADO).write_text(json.dumps(ficha))
            return []

        with patch.object(toque, "relogio_ligado", return_value=False), patch.object(publicar, "rodar", aguardar):
            return self.tocar()

    def test_sem_duvida_explica_o_intervalo(self):
        self.assertIn("intervalo de 30 minutos", self.tentar(False))

    def test_duvida_no_robo_explica_a_parada_da_fila(self):
        self.assertIn("post em dúvida", self.tentar(True))

    def test_leitura_da_conta_traz_cem_e_continua_sem_perder_o_mais_antigo(self):
        self.x.agora = self.hora
        for i in range(101):
            self.x.publicar({"text": str(i)})
        leitor = api.Api(lambda: ("42", {}), self.x.base, lambda: False)
        desde = self.hora - timedelta(minutes=1)
        inicio, _, pagina = leitor.ler_desde(desde)
        self.assertEqual(len(inicio), 100)
        self.assertTrue(pagina)
        fim, _, proxima = leitor.ler_desde(desde, pagina)
        self.assertEqual([p["text"] for p in inicio + fim], [str(i) for i in reversed(range(101))])
        self.assertIsNone(proxima)
