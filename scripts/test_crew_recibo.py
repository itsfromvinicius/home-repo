import itertools
import json
import unittest
from types import SimpleNamespace

from scripts.test_crew_intencoes import GERAL, LOJA, SITE, Ligado


class Ensaio(Ligado):
    def setUp(self):
        super().setUp()
        self.propor(GERAL, "m1")
        self.rodar(LOJA, "responder", "I1", "--versao", 1, "--escolha", "azul")

    def passo(self, nome, *extras):
        return self.rodar(GERAL, "simular", "I1", "--revisao", 2, nome, *extras)["execucao"]

    def reservar(self):
        return self.passo("reservar", "--autorizacao", "ordem-7")

    def test_planejamento_nao_reserva_nem_inicia(self):
        pedido = self.pedidos()["I1"]
        self.assertEqual(pedido["respostas"][0]["evento"], "recebida")
        self.assertNotIn("execucoes", pedido)
        for passo in ("reservar", "entregar", "aceitar"):
            self.recusa(GERAL, "simular", "I1", "--revisao", 2, passo)
        self.recusa(LOJA, "simular", "I1", "--revisao", 2, "reservar", "--autorizacao", "x")
        self.assertEqual(self.pedidos()["I1"], pedido)

    def test_reabrir_pela_outra_entrada_e_aceitar_com_prova(self):
        reserva = self.reservar()
        self.assertEqual(reserva["estado"], "reservado")
        self.assertEqual(self.reservar(), reserva)
        incerto = self.passo("entregar", "--queda", "depois")
        self.assertEqual(incerto["estado"], "incerto")
        self.assertNotIn("inicio", incerto)
        volta = self.propor(LOJA, "t1", "Botão novo", "--juizo", "I1", "--confirmacao", "sim", "--versao", 2)
        self.assertEqual(volta["execucoes"], [incerto])
        self.assertEqual(self.passo("entregar", "--queda", "consulta"), incerto)
        inicio = self.passo("entregar")
        self.assertEqual(inicio["estado"], "iniciado")
        self.assertEqual([c["encontrado"] for c in inicio["consultas"]], [True])
        self.recusa(GERAL, "simular", "I1", "--revisao", 2, "aceitar")
        aceito = self.passo("aceitar", "--prova", "teste-42")
        self.assertEqual(aceito["aceite"]["inicio"], inicio["inicio"]["id"])
        self.assertEqual(aceito["aceite"]["prova"], "teste-42")
        self.assertEqual(aceito["estado"], "aceito")
        self.assertEqual(self.passo("entregar"), aceito)
        self.assertEqual(len(self.pedidos()["I1"]["inicios_simulados"]), 1)

    def test_mudar_conteudo_conserva_incerteza_e_isola_ramo(self):
        self.propor(SITE, "s1")
        self.rodar(SITE, "responder", "I2", "--versao", 1, "--escolha", "verde")
        self.rodar(GERAL, "simular", "I2", "--revisao", 2, "reservar", "--autorizacao", "ordem-8")
        outro = self.pedidos()["I2"]
        self.reservar()
        self.passo("entregar", "--queda", "depois")
        self.rodar(LOJA, "alterar", "I1", "--versao", 2, "--fala", "t2", "--texto", "Outra cor")
        self.recusa(GERAL, "simular", "I1", "--revisao", 2, "entregar")
        self.rodar(LOJA, "responder", "I1", "--versao", 3, "--escolha", "preto")
        nova = ("simular", "I1", "--revisao", 4, "reservar", "--autorizacao", "ordem-9")
        self.recusa(GERAL, *nova)
        antigo = self.passo("conferir")
        self.assertTrue(antigo["interrompida"])
        self.assertEqual(antigo["estado"], "iniciado")
        self.rodar(GERAL, *nova)
        pedidos = self.pedidos()
        self.assertEqual(pedidos["I2"], outro)
        self.assertEqual(len(pedidos["I1"]["execucoes"]), 2)
        self.assertEqual(len(pedidos["I1"]["inicios_simulados"]), 1)


class Ordens(unittest.TestCase):
    def test_destinatario_deduplica_mesmo_sem_o_recibo_do_remetente(self):
        from scripts.crew_recibo_simulado import iniciar

        pedido = dict(id="I1")
        execucao = dict(chave={"pedido": "I1", "revisao": 2}, revisao=2)
        primeiro = iniciar(pedido, execucao, lambda: "antes")
        self.assertEqual(iniciar(pedido, execucao, lambda: "depois"), primeiro)
        self.assertEqual(pedido["inicios_simulados"], [primeiro])

    def test_cada_gravacao_e_um_ponto_de_queda_recuperavel(self):
        from scripts.crew_recibo_simulado import simular

        pedido = dict(id="I1", projeto="loja", respostas=[dict(versao=2)])
        a = SimpleNamespace(revisao=2, autorizacao="ok", passo="reservar", queda=None)
        gravacoes = []
        for passo in ("reservar", "entregar"):
            a.passo = passo
            simular(pedido, a, lambda: gravacoes.append(json.dumps(pedido)), lambda: "agora")
        self.assertEqual(
            [json.loads(g)["execucoes"][0]["estado"] for g in gravacoes],
            ["reservado", "incerto", "incerto", "iniciado"],
        )
        for n, gravacao in enumerate(gravacoes):
            reaberto = json.loads(gravacao)
            execucao = simular(reaberto, a, lambda: None, lambda: "depois")
            self.assertEqual(len(reaberto["inicios_simulados"]), 1)
            self.assertEqual(execucao["estado"], "iniciado")
            if n in (1, 2):
                self.assertEqual(execucao["consultas"][0]["encontrado"], n == 2)

    def test_todas_as_ordens_ate_quatro_falhas_ou_reentregas(self):
        from scripts.crew_recibo_simulado import simular

        for ordem in itertools.product(("antes", "depois", "consulta", None), repeat=4):
            with self.subTest(ordem=ordem):
                salvo = json.dumps(dict(id="I1", projeto="loja", respostas=[dict(versao=2)]))
                a = SimpleNamespace(revisao=2, autorizacao="ok", passo="reservar", queda=None)
                for queda in (None, *ordem, None, None):
                    a.queda = queda
                    pedido = json.loads(salvo)
                    simular(pedido, a, lambda: None, lambda: "agora")
                    salvo = json.dumps(pedido)
                    self.assertLessEqual(len(pedido.get("inicios_simulados", [])), 1)
                    a.passo = "entregar"
                final = json.loads(salvo)
                self.assertEqual(len(final["inicios_simulados"]), 1)
                self.assertEqual(final["execucoes"][0]["estado"], "iniciado")
