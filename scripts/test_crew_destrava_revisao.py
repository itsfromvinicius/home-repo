import unittest

from scripts import test_crew_destrava as base
from scripts.fabrica import test_espera_do_adiamento as adiamento
from scripts.fabrica.test_passo import HEAD
from scripts.fabrica.test_pergunta_ao_dono import parecer
from scripts.fabrica.test_rigor import ARMA, oficial
from scripts.fabrica.test_sim_no_pedido import Pedida

CONSELHO = "Não, o dono perde o aviso."


class PerguntaDaRevisao(base.CasoDaMescla):
    def com_pergunta(self, area, pergunta, revisao=None):
        self.parar(revisao or parecer(HEAD, "sim", 1))
        corpo = f"## Spec: PASS\n\n## Para o dono decidir\n\n**{area}:** {pergunta}\n\nRecomendo: {CONSELHO}\n"
        dono = dict(id=90, user=dict(login="dono"), author_association="OWNER")
        self.api.comentarios.append(dict(dono, body=f"{corpo}\n---\n\n<!-- factory:reviewed {HEAD} -->"))

    def test_pergunta_da_revisao_aparece_e_o_sim_destrava(self):
        self.com_pergunta("produto", "O aviso pode sumir sozinho?")
        self.t.varrer(self.api)
        d = self.aberta()
        self.assertEqual("A trava fica mais firme", d["titulo"])
        self.assertIn("A revisão pergunta: O aviso pode sumir sozinho?", d["saber"])
        self.assertIn(f"A revisão recomenda: {CONSELHO}", d["saber"])
        self.assertEqual("Não entra", d["recomendada"])
        self.responde("Pode entrar")
        self.t.aplicar(self.api)
        self.assertEqual(1, len(self.sims()))
        self.agenda()
        self.assertEqual(set(), self.nomes())

    def test_area_proibida_da_revisao_vai_ao_chief(self):
        casos = [(area, "Pode entrar assim?") for area in ("dinheiro", "publicação", "segredo", "permissão")]
        for area, pergunta in [*casos, ("regra de mescla", "Posso gastar mais?")]:
            with self.subTest(area):
                self.t.guardar_avisados({})
                self.com_pergunta(area, pergunta, oficial(pessoa="sim"))
                antes = len(self.avisos("não passa pela tela"))
                self.t.varrer(self.api)
                self.assertEqual([], self.destrava())
                self.assertEqual(antes + 1, len(self.avisos("não passa pela tela")))

    def test_revisao_nova_sem_pergunta_nao_reaproveita_a_velha(self):
        self.com_pergunta("produto", "O aviso pode sumir sozinho?")
        nova = dict(self.api.comentarios[-1], body=f"<!-- factory:reviewed {HEAD} -->")
        self.api.comentarios.append(nova)
        self.t.varrer(self.api)
        self.assertEqual([], self.destrava())
        self.assertTrue(self.avisos("não deixou a pergunta escrita"))

    def test_sim_que_adia_a_prova_diz_o_que_falta_provar(self):
        self.parar(adiamento.parecer(), adiamento.GRAVE, adiamento.ADIA)
        self.t.varrer(self.api)
        self.assertIn("Falta provar: ver o mapa andar na próxima spec", self.aberta()["saber"])


class DoPedido(Pedida, base.Gravavel):
    pass


class PortaSemVoltaGrande(base.CasoDaMescla):
    def parar_do_pedido(self, patch="+x", cartao=base.CARTAO):
        self.api = DoPedido("scripts/x.py")
        self.api.arquivos[0]["patch"] = patch
        self.rodar(self.api)
        self.api.pr["body"] = f"{cartao}- **Door:** one-way\n"

    def test_discordancia_do_revisor_vai_a_tela_e_um_sim_basta(self):
        self.parar_do_pedido()
        self.api.parecer("one-way", "grande")
        self.rodar(self.api)
        self.assertEqual({base.estado.PESSOA}, self.nomes())
        self.t.varrer(self.api)
        self.assertIn("a trava fica mais firme", self.aberta()["saber"])
        self.responde("Pode entrar")
        self.t.aplicar(self.api)
        self.assertEqual(1, len(self.sims()))
        self.agenda()
        self.assertEqual(set(), self.nomes())
        self.assertIn(ARMA, self.agenda())

    def test_acesso_a_segredo_marcado_pelo_script_nao_passa_pela_tela(self):
        dados = {"head": HEAD, "corpo": "", "arquivos": [], "registros": [], "sim_do_pedido": "acrescenta segredo"}
        pedido = base.paradas_do_dono.pedido_da_revisao(dados, [])
        self.assertEqual(base.paradas_do_dono.FORA_DA_TELA, pedido)


if __name__ == "__main__":
    unittest.main()
