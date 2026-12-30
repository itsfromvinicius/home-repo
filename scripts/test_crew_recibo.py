import itertools
import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from scripts.test_crew_intencoes import GERAL, LOJA, SITE, Ligado


class Ensaio(Ligado):
    def setUp(self):
        super().setUp()
        self.propor(GERAL, "m1")
        self.rodar(LOJA, "responder", "I1", "--versao", 1, "--escolha", "azul")

    def gravado(self):
        with open(self.registro, encoding="utf-8") as arquivo:
            return next(p for p in map(json.loads, arquivo) if p["id"] == "I1")

    def passo(self, nome, *extras):
        retorno = self.rodar(GERAL, "simular", "I1", "--revisao", 2, nome, *extras)
        self.assertIs(retorno["simulado"], True)
        self.assertIs(retorno["autoria_verificada"], False)
        return retorno["execucao"]

    def reservar(self):
        return self.passo("reservar", "--autorizacao", "ordem-7")

    def test_revisao_obrigatoria_na_entrada(self):
        processo = self.abrir(GERAL, "simular", "I1", "reservar", "--autorizacao", "ordem-7")
        _, erro = processo.communicate(timeout=60)
        self.assertEqual(processo.returncode, 2)
        self.assertIn("--revisao", erro)

    def test_reserva_nao_e_inicio_e_incerteza_impede_fechar(self):
        self.reservar()
        aceitar = ("simular", "I1", "--revisao", 2, "aceitar", "--prova", "teste-42")
        reserva = self.gravado()
        self.assertEqual(reserva["execucoes"][0]["estado"], "reservado")
        self.assertNotIn("inicio", reserva["execucoes"][0])
        self.assertNotIn("aceite", reserva["execucoes"][0])
        processo = self.abrir(GERAL, *aceitar)
        saida, erro = processo.communicate(timeout=60)
        self.assertEqual(self.gravado(), reserva)
        self.assertTrue(saida, erro)
        self.assertFalse(json.loads(saida)["ok"])
        self.passo("entregar", "--queda", "antes")
        incerto = self.gravado()
        self.recusa(GERAL, *aceitar)
        self.assertEqual(self.gravado(), incerto)
        fechar = ("fechar", "I1", "--versao", 2, "--nota", "fim")
        self.assertIn("incerto", self.recusa(GERAL, *fechar))
        self.assertEqual(self.gravado(), incerto)
        self.passo("entregar")
        self.rodar(GERAL, *fechar)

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
        self.rodar(GERAL, "fechar", "I1", "--versao", 3, "--nota", "entregue")

    def test_mudar_conteudo_conserva_incerteza_e_isola_ramo(self):
        self.propor(SITE, "s1")
        self.rodar(SITE, "responder", "I2", "--versao", 1, "--escolha", "verde")
        self.rodar(GERAL, "simular", "I2", "--revisao", 2, "reservar", "--autorizacao", "ordem-8")
        outro = self.pedidos()["I2"]
        self.reservar()
        self.passo("entregar", "--queda", "depois")
        self.rodar(LOJA, "alterar", "I1", "--versao", 2, "--fala", "t2", "--texto", "Outra cor")
        self.assertEqual(self.gravado()["alterado_em"], 3)
        self.recusa(GERAL, "simular", "I1", "--revisao", 2, "entregar")
        self.rodar(LOJA, "responder", "I1", "--versao", 3, "--escolha", "preto")
        nova = ("simular", "I1", "--revisao", 4, "reservar", "--autorizacao", "ordem-9")
        self.recusa(GERAL, *nova)
        antigo = self.passo("conferir")
        self.assertTrue(antigo["interrompida"])
        self.assertEqual(antigo["estado"], "iniciado")
        interrompido = self.gravado()
        self.recusa(GERAL, "simular", "I1", "--revisao", 2, "aceitar", "--prova", "antiga")
        self.assertEqual(self.gravado(), interrompido)
        self.rodar(GERAL, *nova)
        anterior, atual = self.gravado()["execucoes"]
        self.assertEqual(anterior["chave"]["conteudo"], 1)
        self.assertEqual((atual["chave"]["conteudo"], atual["chave"]["revisao"]), (3, 4))
        pedidos = self.pedidos()
        self.assertEqual(pedidos["I2"], outro)
        self.assertEqual(len(pedidos["I1"]["execucoes"]), 2)
        self.assertEqual(len(pedidos["I1"]["inicios_simulados"]), 1)

    def test_fronteiras(self):
        def passo(n, nome):
            return ("simular", "I1", "--revisao", n, nome, "--autorizacao", "ok")

        for n in (1, 3):
            self.recusa(GERAL, *passo(n, "reservar"))
        self.recusa(GERAL, *passo(2, "entregar"))
        self.reservar()
        self.recusa(GERAL, *passo(1, "entregar"))
        self.assertEqual(self.passo("conferir")["estado"], "reservado")
        self.passo("entregar", "--queda", "depois")
        aceitar = ("simular", "I1", "--revisao", 2, "aceitar", "--prova", "teste-42")
        self.assertIn("início confirmado", self.recusa(GERAL, *aceitar))
        self.passo("conferir")
        self.rodar(GERAL, *aceitar)
        self.recusa(GERAL, *aceitar)
        self.rodar(LOJA, "responder", "I1", "--versao", 2, "--escolha", "verde")
        self.assertNotIn("interrompida", self.passo("conferir"))
        self.rodar(GERAL, *passo(3, "reservar"))

    def test_so_a_ultima_resposta_pode_reservar_o_mesmo_conteudo(self):
        self.rodar(LOJA, "responder", "I1", "--versao", 2, "--escolha", "verde")
        antes = self.gravado()
        self.recusa(GERAL, "simular", "I1", "--revisao", 2, "reservar", "--autorizacao", "ok")
        self.assertEqual(self.gravado(), antes)

    def test_antiga(self):
        self.rodar(LOJA, "alterar", "I1", "--versao", 2, "--texto", "outra", "--fala", "m2")
        self.recusa(GERAL, "simular", "I1", "--revisao", 2, "reservar", "--autorizacao", "ok")

    def test_legado_sem_versao_do_conteudo(self):
        pedido = self.gravado()
        pedido.pop("alterado_em", None)
        pedido["versao"] = 3
        pedido["texto"] = "Novo texto sem resposta"
        arquivo = Path(self.registro)
        arquivo.write_text(json.dumps(pedido), encoding="utf-8")
        self.recusa(GERAL, "simular", "I1", "--revisao", 2, "reservar", "--autorizacao", "ok")
        self.assertEqual(self.gravado(), pedido)
        self.rodar(LOJA, "responder", "I1", "--versao", 3, "--escolha", "verde")
        self.rodar(GERAL, "simular", "I1", "--revisao", 4, "reservar", "--autorizacao", "ok")
        self.assertEqual(self.gravado()["execucoes"][0]["chave"]["conteudo"], 3)

    def test_id_repetido_nao_apaga_incerteza(self):
        arquivo = Path(self.registro)
        antigo = arquivo.read_bytes()
        self.reservar()
        self.passo("entregar", "--queda", "depois")
        repetido = arquivo.read_bytes() + antigo
        arquivo.write_bytes(repetido)
        self.recusa(GERAL, "simular", "I1", "--revisao", 2, "reservar", "--autorizacao", "ok")
        self.assertEqual(arquivo.read_bytes(), repetido)

    def test_conflito_no_inicio_nao_duplica_nem_aceita(self):
        self.reservar()
        self.passo("entregar", "--queda", "depois")
        original = Path(self.registro).read_text(encoding="utf-8")
        for campo in ("id", "chave"):
            pedido = json.loads(original)
            inicio = pedido["inicios_simulados"][0]
            inicio[campo] = "I1:9" if campo == "id" else dict(inicio["chave"], revisao=9)
            Path(self.registro).write_text(json.dumps(pedido), encoding="utf-8")
            self.passo("entregar")
            salvo = self.gravado()
            self.assertEqual(salvo["inicios_simulados"], [inicio])
            self.assertEqual(salvo["execucoes"][0]["estado"], "incerto")

    def test_inicio_correto_seguido_de_outro_contraditorio(self):
        self.reservar()
        self.passo("entregar", "--queda", "depois")
        incerto = self.gravado()
        self.passo("conferir")
        iniciado = self.gravado()
        self.assertEqual(iniciado["execucoes"][0]["estado"], "iniciado")
        correto = iniciado["inicios_simulados"][0]
        conflitos = (dict(correto, chave=dict(correto["chave"], revisao=9)), dict(correto, id="I1:9"))
        for segundo, passo in itertools.product(conflitos, ("entregar", "conferir", "aceitar")):
            with self.subTest(passo=passo, segundo=segundo):
                pedido = iniciado if passo == "aceitar" else incerto
                inicios = [correto, segundo]
                Path(self.registro).write_text(json.dumps(dict(pedido, inicios_simulados=inicios)), encoding="utf-8")
                if passo == "aceitar":
                    self.recusa(GERAL, "simular", "I1", "--revisao", 2, passo, "--prova", "teste-42")
                else:
                    self.passo(passo)
                salvo = self.gravado()
                self.assertEqual(salvo["inicios_simulados"], inicios)
                self.assertEqual(salvo["execucoes"][0]["estado"], "incerto")
                self.assertNotIn("aceite", salvo["execucoes"][0])

    def test_aceite_reconfere_destinatario(self):
        self.reservar()
        self.passo("entregar")
        pedido = self.gravado()
        pedido["inicios_simulados"][0]["id"] = "I1:9"
        Path(self.registro).write_text(json.dumps(pedido), encoding="utf-8")
        self.recusa(GERAL, "simular", "I1", "--revisao", 2, "aceitar", "--prova", "teste-42")
        execucao = self.gravado()["execucoes"][0]
        self.assertEqual(execucao["estado"], "incerto")
        self.assertNotIn("aceite", execucao)

    def test_nova_resposta_interrompe_a_reserva_do_mesmo_conteudo(self):
        self.reservar()
        self.rodar(LOJA, "responder", "I1", "--versao", 2, "--escolha", "verde")
        interrompido = self.gravado()
        self.assertIn("interrompida", self.recusa(GERAL, "simular", "I1", "--revisao", 2, "entregar"))
        self.assertEqual(self.gravado(), interrompido)
        self.assertNotIn("inicios_simulados", interrompido)

    def test_inicio_confirmado_que_sumiu_do_destinatario_nao_recomeca(self):
        self.reservar()
        self.assertEqual(self.passo("entregar")["estado"], "iniciado")
        pedido = self.gravado()
        pedido["inicios_simulados"] = []
        Path(self.registro).write_text(json.dumps(pedido), encoding="utf-8")
        for passo in ("conferir", "entregar"):
            self.assertEqual(self.passo(passo)["estado"], "incerto")
            self.assertEqual(self.gravado()["inicios_simulados"], [])

    def test_fechar_reconfere_e_preserva_o_inicio(self):
        self.reservar()
        self.passo("entregar")
        pedido = self.gravado()
        for inicios in ([], [dict(pedido["inicios_simulados"][0], id="I1:9")]):
            with self.subTest(inicios=inicios):
                Path(self.registro).write_text(json.dumps(dict(pedido, inicios_simulados=inicios)), encoding="utf-8")
                self.assertIn("incerto", self.recusa(GERAL, "fechar", "I1", "--versao", 2, "--nota", "fim"))
                salvo = self.gravado()
                self.assertEqual(salvo["execucoes"], [dict(pedido["execucoes"][0], estado="incerto")])
                self.assertEqual(salvo["inicios_simulados"], inicios)
                self.assertIsNone(salvo["recibo"])
                self.assertEqual(salvo["estado"], "aberta")

    def test_reconferir_apos_aceite_preserva_prova(self):
        self.reservar()
        self.passo("entregar")
        aceito = self.passo("aceitar", "--prova", "teste-42")
        pedido = self.gravado()
        arquivo = Path(self.registro)
        arquivo.write_text(json.dumps(dict(pedido, inicios_simulados=[])), encoding="utf-8")
        self.recusa(GERAL, "fechar", "I1", "--versao", 2, "--nota", "fim")
        salvo = self.gravado()
        self.assertEqual(salvo["execucoes"], [dict(aceito, estado="incerto")])
        arquivo.write_text(json.dumps(dict(salvo, inicios_simulados=pedido["inicios_simulados"])), encoding="utf-8")
        volta = self.passo("conferir")
        self.assertEqual(volta["estado"], "aceito")
        self.assertEqual(volta["aceite"], aceito["aceite"])

    def test_abandonar_conflito_nao_apaga_nem_reinicia(self):
        self.reservar()
        self.passo("entregar", "--queda", "depois")
        pedido = self.gravado()
        pedido["inicios_simulados"][0]["id"] = "I1:9"
        Path(self.registro).write_text(json.dumps(pedido), encoding="utf-8")
        self.passo("conferir")
        self.rodar(LOJA, "responder", "I1", "--versao", 2, "--escolha", "verde")
        antes = self.gravado()
        comando = ("simular", "I1", "--versao", 2)
        self.recusa(GERAL, *comando, "abandonar", "--prova", " ")
        self.recusa(GERAL, *comando, "abandonar", "--prova", "ok", "--queda", "consulta")
        self.assertEqual(self.gravado(), antes)
        self.rodar(GERAL, *comando, "abandonar", "--prova", "parecer-7")
        salvo = self.gravado()
        execucao = salvo["execucoes"][0]
        self.assertEqual(execucao["estado"], "abandonado")
        self.assertEqual(execucao["abandono"]["prova"], "parecer-7")
        self.assertTrue(execucao["abandono"]["quando"])
        self.assertEqual(execucao["consultas"], antes["execucoes"][0]["consultas"])
        self.assertEqual(salvo["inicios_simulados"], pedido["inicios_simulados"])
        for passo in ("entregar", "reservar", "aceitar", "abandonar", "conferir"):
            self.recusa(GERAL, *comando, passo, "--prova", "outra", "--autorizacao", "outra")
        self.assertEqual(self.gravado(), salvo)
        self.rodar(GERAL, "fechar", "I1", "--versao", 3, "--nota", "sem repetir")

    def test_abandono_exige_contradicao(self):
        self.reservar()
        comando = ("simular", "I1", "--revisao", 2, "abandonar", "--prova", "parecer")
        for queda in ("antes", "depois"):
            self.passo("entregar", "--queda", queda)
            antes = self.gravado()
            self.recusa(GERAL, *comando)
            self.assertEqual(self.gravado(), antes)

    def test_revisoes_com_inicios_distintos_nao_conflitam(self):
        self.reservar()
        self.passo("entregar")
        self.rodar(LOJA, "responder", "I1", "--versao", 2, "--escolha", "verde")
        nova = ("simular", "I1", "--revisao", 3)
        self.rodar(GERAL, *nova, "reservar", "--autorizacao", "ordem-8")
        self.rodar(GERAL, *nova, "entregar")
        pedido = self.gravado()
        inicios = pedido["inicios_simulados"]
        self.assertEqual([i["id"] for i in inicios], ["I1:2", "I1:3"])
        self.assertEqual([i["chave"]["tentativa"] for i in inicios], [1, 1])
        for execucao, inicio in zip(pedido["execucoes"], inicios, strict=True):
            self.assertEqual(execucao["estado"], "iniciado")
            self.assertEqual(execucao["inicio"], inicio)
            self.assertEqual(execucao["chave"], inicio["chave"])
        self.passo("conferir")
        self.rodar(GERAL, *nova, "conferir")
        self.assertEqual(self.gravado(), pedido)

    def test_legado_nao_reserva_resposta_de_versao_futura(self):
        pedido = self.gravado()
        pedido.pop("alterado_em")
        pedido["versao"] = 1
        Path(self.registro).write_text(json.dumps(pedido), encoding="utf-8")
        self.recusa(GERAL, "simular", "I1", "--revisao", 2, "reservar", "--autorizacao", "ok")
        self.assertEqual(self.gravado(), pedido)

    def test_entrada_nao_comprova_autoria(self):
        self.assertFalse(self.reservar()["autoria_verificada"])
        pedido = self.gravado()
        self.assertFalse(pedido["respostas"][0]["autoria_verificada"])
        self.assertFalse(pedido["execucoes"][0]["autoria_verificada"])
        self.assertEqual(pedido["execucoes"][0]["chave"]["tentativa"], 1)
        self.passo("entregar")
        fechamento = self.rodar(GERAL, "fechar", "I1", "--versao", 2, "--nota", "fim")
        self.assertIs(fechamento["recibo"]["autoria_verificada"], False)
        self.assertIs(self.gravado()["recibo"]["autoria_verificada"], False)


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

        pedido = dict(id="I1", projeto="loja", versao=2, respostas=[dict(versao=2)])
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
                salvo = json.dumps(dict(id="I1", projeto="loja", versao=2, respostas=[dict(versao=2)]))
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
