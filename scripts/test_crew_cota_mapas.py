import datetime
import json
import os
import unittest

from scripts.test_crew_frentes import FILHAS, MAPA, MAPA_ABERTO, MAPA_VELHO, FrentesCase, issue


class CotaDosMapas(FrentesCase):
    def setUp(self):
        super().setUp()
        self.mapas = self.crew.module("crew_cota_mapas")

    def rodar(self, usado, atraso_min=0):
        feita = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=atraso_min)
        janelas = {"5h": dict(usado=usado, reset="2027-01-01T15:00:00Z", status="allowed"), "7d": None}
        self.gravar("_cota.json", dict(at=feita.strftime("%Y-%m-%dT%H:%M:%SZ"), janelas=janelas))
        self.crew.module("crew_frentes").refresh(agora=True)
        self.mapas.rodada()

    def usos(self, chave):
        return {momento: lida["janelas"]["5h"]["usado"] for momento, lida in self.mapas.lidas().get(chave, {}).items()}

    def fechar(self, numero):
        self.github.issues = [dict(i, state="closed") if i["number"] == numero else i for i in self.github.issues]

    def test_anota_antes_uma_vez_e_depois_quando_o_mapa_acaba(self):
        aberta = [dict(f, state="closed") for f in FILHAS[506]]
        self.addCleanup(FILHAS.__setitem__, 506, FILHAS[506])
        self.rodar(10)
        self.rodar(20)
        self.assertEqual({"antes": 10}, self.usos("Test#506"))
        FILHAS[506] = aberta
        self.fechar(MAPA_ABERTO["number"])
        self.rodar(35)
        self.rodar(50)
        self.assertEqual({"antes": 10, "depois": 35}, self.usos("Test#506"))

    def test_mapa_fechado_com_spec_em_andamento_ainda_nao_acabou(self):
        self.rodar(10)
        self.assertEqual("closed", MAPA["state"])
        self.assertEqual({"antes": 10}, self.usos("Test#26"))

    def test_basta_uma_filha_aberta_ou_uma_spec_aberta_para_o_mapa_seguir(self):
        mapa = dict(aberta=False, continuacoes=[], filhas=[dict(aberta=False), dict(aberta=True)])
        self.assertTrue(self.mapas.em_andamento(mapa))
        self.assertTrue(self.mapas.em_andamento(dict(mapa, continuacoes=[dict(numero=1)], filhas=[])))
        self.assertFalse(self.mapas.em_andamento(dict(mapa, filhas=[dict(aberta=False)])))

    def test_mapa_que_ja_chegou_fechado_e_frente_sem_mapa_ficam_de_fora(self):
        self.rodar(10)
        self.assertEqual({}, self.usos("Test#%d" % MAPA_VELHO["number"]))
        self.assertEqual({}, self.usos("Test#90"))

    def test_leitura_velha_nao_vira_registro(self):
        self.rodar(10, atraso_min=60)
        self.assertEqual({}, self.mapas.lidas())

    def test_mapa_reaberto_perde_o_depois_e_guarda_o_antes(self):
        self.github.issues = [issue(700, "Novo", rotulos=["wayfinder:map"])]
        self.rodar(10)
        self.fechar(700)
        self.rodar(20)
        self.github.issues = [issue(700, "Novo", rotulos=["wayfinder:map"])]
        self.rodar(30)
        self.assertEqual({"antes": 10}, self.usos("Test#700"))

    def test_o_periodo_escolhe_os_mapas_que_o_cruzam(self):
        os.makedirs(self.state, exist_ok=True)
        leitura = lambda dia: dict(at="2026-12-%02dT10:00:00Z" % dia, janelas={})
        registro = {
            "a#1": dict(antes=leitura(1), depois=leitura(2)),
            "a#2": dict(antes=leitura(5), depois=leitura(12)),
            "a#3": dict(antes=leitura(11)),
            "a#4": dict(antes=leitura(25)),
            "a#5": dict(antes=leitura(8), depois=leitura(10)),
            "a#6": dict(antes=leitura(20)),
        }
        with open(self.mapas.arquivo(), "w", encoding="utf-8") as f:
            json.dump(registro, f)
        dia = lambda n: datetime.datetime(2026, 12, n, 10, tzinfo=datetime.timezone.utc)
        self.assertEqual(["a#2", "a#3", "a#5", "a#6"], list(self.mapas.no_periodo(dia(10), dia(20))))

    def test_a_rodada_do_vigia_anota(self):
        self.gravar("_cota.json", dict(at=datetime.datetime.now(datetime.timezone.utc).isoformat(), janelas={}))
        self.crew.module("crew_vigia").rodada("chief")
        self.assertIn("antes", self.mapas.lidas()["Test#506"])


if __name__ == "__main__":
    unittest.main()
