import argparse
import unittest
from unittest import mock

from scripts import crew
from scripts.fabrica import espera_sim, estado, porta, rigor
from scripts.fabrica import test_espera_sim as espera
from scripts.fabrica.test_passo import ACHADO, HEAD, VELHO
from scripts.fabrica.test_rigor import ARMA, Protegida, com_sim, oficial
from scripts.freios.github_api import sim_herdado
from scripts.freios.registro_da_pr import grave

crew_sim = crew.module("crew_sim")


class Gravavel(Protegida):
    def pedir(self, metodo, caminho, corpo=None):
        if metodo == "POST" and caminho == "pulls/12/reviews":
            dados = {"author_association": "OWNER", "submitted_at": "2027-01-02T00:00:00Z"}
            return self.revisoes.append(dict(corpo, **dados))
        return super().pedir(metodo, caminho, corpo)


class Sim(unittest.TestCase):
    rodar, parada = espera.Espera.rodar, espera.Espera.parada
    editar, posta = espera.Espera.editar, espera.Espera.posta
    nomes, agenda = espera.Espera.nomes, espera.Espera.agenda

    def setUp(self):
        espera.Espera.setUp(self)
        self.enterContext(mock.patch.dict("os.environ", GITHUB_ACTIONS=""))

    def esperando(self, *revisoes):
        self.api = Gravavel(espera.TRAVA)
        self.api.revisoes = list(revisoes) or [oficial()]
        self.rodar(self.api)
        return self.api

    def publicadas(self):
        return [um["body"] for um in self.api.revisoes if "Sim do dono" in um["body"]]

    def recusa(self, trecho, fala="pode entrar"):
        with self.assertRaisesRegex(crew_sim.Recusa, trecho):
            crew_sim.registrar_sim(self.api, 12, fala)
        self.assertEqual([], self.publicadas())

    def test_um_sim_retira_a_etiqueta_e_a_fabrica_mescla(self):
        self.esperando()
        feito = crew_sim.registrar_sim(self.api, 12, "pode entrar")
        self.assertEqual((HEAD, "registrado"), (feito["head"], feito["sim"]))
        (registro,) = self.publicadas()
        for linha in ("Revisor: agent-review (execução 1)", "Risco: BAIXA", "Muda o produto: não"):
            self.assertIn(linha, registro)
        self.assertIn("Exige pessoa: sim\nSim do dono: pode entrar\nAchados: 0", registro)
        self.agenda()
        self.assertEqual(set(), self.nomes())
        self.assertIn(ARMA, self.agenda())

    def test_repetir_o_comando_nao_publica_outro_registro(self):
        self.esperando()
        crew_sim.registrar_sim(self.api, 12, "pode entrar")
        self.assertEqual("já registrado", crew_sim.registrar_sim(self.api, 12, "pode entrar")["sim"])
        self.assertEqual(1, len(self.publicadas()))

    def test_ponta_nova_com_conteudo_pede_outro_sim(self):
        self.esperando()
        crew_sim.registrar_sim(self.api, 12, "pode entrar")
        self.api.pr["head"]["sha"] = VELHO
        self.api.pr["body"] = self.api.pr["body"].replace(HEAD, VELHO)
        self.api.revisoes.append(oficial(2, head=VELHO))
        self.agenda()
        self.assertNotIn(ARMA, self.agenda())
        self.assertEqual({estado.PESSOA}, self.nomes())

    def test_juncao_da_main_depois_do_sim_mescla_sem_outro_sim(self):
        self.esperando()
        crew_sim.registrar_sim(self.api, 12, "pode entrar")
        self.agenda()
        self.api.pr["head"]["sha"] = VELHO
        mescla = (*ARMA[:-1], VELHO)
        self.enterContext(mock.patch.object(sim_herdado, "buscar"))
        pais = mock.patch.object(sim_herdado, "antes_da_juncao", side_effect=lambda _, head: {VELHO: HEAD}.get(head))
        self.enterContext(pais)
        self.assertIn(mescla, self.agenda())
        self.assertEqual("já registrado", crew_sim.registrar_sim(self.api, 12, "pode entrar")["sim"])
        recado = {"body": f"Correção do registro {HEAD}: x", "author_association": "OWNER", "user": {"login": "d"}}
        self.api.comentarios.append(dict(recado, id=99, created_at="2027-01-03T00:00:00Z"))
        self.assertNotIn(mescla, self.agenda())

    def test_pr_bloqueada_depois_da_juncao_nao_pede_prova_de_novo(self):
        self.esperando()
        crew_sim.registrar_sim(self.api, 12, "pode entrar")
        self.api.pr["head"]["sha"] = VELHO
        self.api.pr["labels"] = [{"name": estado.BLOQUEIO}]
        self.api.pr["body"] = self.api.pr["body"].replace("BAIXA", "ALTA")
        self.enterContext(mock.patch.object(sim_herdado, "buscar"))
        for anterior, motivo in ((HEAD, "liberação pendente"), (None, "falta revisão")):
            with (
                self.subTest(motivo),
                mock.patch.object(sim_herdado, "antes_da_juncao", return_value=anterior),
            ):
                self.agenda()
                self.assertIn(f"Motivo: {motivo}", self.api.comentarios[-1]["body"])

    def test_parecer_ausente_recusa_e_diz_o_que_falta(self):
        self.esperando()
        self.api.revisoes = []
        self.recusa("falta um parecer que aprove este commit: nenhum")
        self.api.revisoes = [oficial(head=VELHO)]
        self.recusa("(?s)falta um parecer que aprove este commit: .*head")

    def test_parecer_so_em_comentario_recusa(self):
        self.esperando()
        comentario = dict(oficial(), id=99, user={"login": "dono"}, created_at="2027-01-01T00:00:00Z")
        del comentario["submitted_at"], comentario["commit_id"]
        self.api.revisoes, self.api.comentarios = [], [comentario]
        self.recusa("falta um parecer que aprove este commit")

    def test_mudar_o_comando_do_sim_pede_o_sim(self):
        nome = "scripts/crew_sim.py"
        self.assertTrue(grave([nome]))
        self.assertTrue(rigor.trava_da_fabrica(nome))
        self.assertTrue(any(regra.match(nome) for regra in porta.VETOS.values()))

    def test_achado_aberto_recusa_e_mostra_qual(self):
        self.esperando(oficial(achado=ACHADO))
        self.recusa("(?s)achado aberto.*nada chama a peça")

    def test_achado_ou_correcao_recusam_antes_e_depois_do_sim(self):
        correcao = dict(oficial(), body=f"Correção do registro {HEAD}: x")
        for novo, trecho in ((oficial(2, achado=ACHADO), "achado aberto"), (correcao, "foi corrigido")):
            with self.subTest(trecho):
                self.esperando(oficial(), novo)
                self.recusa(trecho)
                self.esperando()
                crew_sim.registrar_sim(self.api, 12, "pode entrar")
                self.api.revisoes.append(novo)
                with self.assertRaisesRegex(crew_sim.Recusa, trecho):
                    crew_sim.registrar_sim(self.api, 12, "pode entrar")
                self.assertEqual(1, len(self.publicadas()))

    def test_pr_fechada_recusa(self):
        self.esperando()
        self.api.pr["state"] = "closed"
        self.recusa("não está aberta")

    def test_fala_vazia_ou_dentro_do_actions_recusa(self):
        self.esperando()
        self.recusa("Sim do dono exige", fala="  ")
        with mock.patch.dict("os.environ", GITHUB_ACTIONS="true"):
            self.recusa("Sim do dono exige")

    def test_etiqueta_retirada_e_comentario_solto_nao_valem_como_sim(self):
        self.esperando()
        solto = dict(com_sim(), id=99, user={"login": "dono"}, created_at="2027-01-03T00:00:00Z")
        del solto["submitted_at"], solto["commit_id"]
        self.api.comentarios.append(solto)
        self.agenda()
        self.assertEqual({estado.PESSOA}, self.nomes())
        self.api.pr["labels"] = []
        self.assertNotIn(ARMA, self.agenda())
        self.assertTrue(self.api.comentarios)
        self.assertIsNotNone(espera_sim.anotada(self.api.comentarios))
        self.assertEqual("registrado", crew_sim.registrar_sim(self.api, 12, "sim")["sim"])

    def test_github_que_nao_reconhece_o_dono_vira_recusa(self):
        self.esperando()
        with mock.patch.object(self.api, "pedir", side_effect=self.sem_dono):
            with self.assertRaisesRegex(crew_sim.Recusa, "não reconheceu"):
                crew_sim.registrar_sim(self.api, 12, "sim")

    def test_ponta_que_muda_durante_o_comando_vira_recusa(self):
        self.esperando()
        with mock.patch.object(self.api, "pedir", side_effect=self.empurra_depois):
            with self.assertRaisesRegex(crew_sim.Recusa, "a ponta mudou"):
                crew_sim.registrar_sim(self.api, 12, "sim")

    def empurra_depois(self, metodo, caminho, corpo=None):
        dito = Gravavel.pedir(self.api, metodo, caminho, corpo)
        if metodo == "POST":
            self.api.pr["head"]["sha"] = VELHO
        return dito

    def test_pr_bloqueada_grava_o_sim_e_avisa(self):
        self.esperando()
        self.assertNotIn("aviso", crew_sim.registrar_sim(self.api, 12, "sim"))
        self.api.pr["labels"] = [{"name": estado.BLOQUEIO}]
        self.assertIn(estado.BLOQUEIO, crew_sim.registrar_sim(self.api, 12, "sim")["aviso"])

    def sem_dono(self, metodo, caminho, corpo=None):
        if metodo == "POST":
            return self.api.revisoes.append(dict(corpo, author_association="MEMBER", submitted_at="2027-01-02"))
        return Gravavel.pedir(self.api, metodo, caminho, corpo)

    def test_comando_do_crew_so_do_superior(self):
        time = mock.Mock()
        time.module.return_value.so_o_superior.side_effect = RuntimeError("só o superior")
        with mock.patch.object(crew_sim, "crew", time), self.assertRaisesRegex(RuntimeError, "só o superior"):
            crew_sim.comando(argparse.Namespace(pr="12", fala="sim"))


if __name__ == "__main__":
    unittest.main()
