import json
from pathlib import Path

from scripts.test_crew_intencoes import GERAL, LOJA
from scripts.test_crew_recibo import ComResposta


class Abandono(ComResposta):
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

    def test_recusas_do_inicio_contraditorio_dizem_como_sair(self):
        self.reservar()
        self.passo("entregar")
        pedido = self.gravado()
        pedido["inicios_simulados"][0]["id"] = "I1:9"
        Path(self.registro).write_text(json.dumps(pedido), encoding="utf-8")
        for passo in ("conferir", "conferir", "entregar"):
            self.assertEqual(self.passo(passo)["estado"], "incerto")
        saida = "crew.py intencoes simular I1 --versao 2 abandonar --prova"
        self.assertIn(saida, self.recusa(GERAL, "fechar", "I1", "--versao", 2, "--nota", "fim"))
        self.rodar(LOJA, "responder", "I1", "--versao", 2, "--escolha", "verde")
        nova = ("simular", "I1", "--versao", 3, "reservar", "--autorizacao", "ordem-8")
        self.assertIn(saida, self.recusa(GERAL, *nova))
        self.rodar(GERAL, *saida.split()[2:], "parecer-7")
        self.assertEqual(self.rodar(GERAL, *nova)["execucao"]["estado"], "reservado")

    def test_recusa_aponta_a_revisao_incerta_entre_varias(self):
        self.reservar()
        self.passo("entregar")
        self.rodar(LOJA, "responder", "I1", "--versao", 2, "--escolha", "verde")
        nova = ("simular", "I1", "--versao", 3)
        self.rodar(GERAL, *nova, "reservar", "--autorizacao", "ordem-8")
        self.rodar(GERAL, *nova, "entregar")
        self.sumir_inicio()
        fechar = ("fechar", "I1", "--versao", 3, "--nota", "fim")
        for revisao in (2, 3):
            saida = f"crew.py intencoes simular I1 --versao {revisao} abandonar --prova"
            self.assertIn(saida, self.recusa(GERAL, *fechar))
            self.rodar(GERAL, *saida.split()[2:], "parecer-7")
        self.rodar(GERAL, *fechar)

    def test_abandono_exige_contradicao(self):
        self.reservar()
        comando = ("simular", "I1", "--revisao", 2, "abandonar", "--prova", "parecer")
        for queda in ("antes", "depois"):
            self.passo("entregar", "--queda", queda)
            antes = self.gravado()
            self.recusa(GERAL, *comando)
            self.assertEqual(self.gravado(), antes)

    def sumir_inicio(self):
        pedido = dict(self.gravado(), inicios_simulados=[])
        Path(self.registro).write_text(json.dumps(pedido), encoding="utf-8")
        return pedido

    def test_inicio_sumido_so_se_abandona_depois_de_conferir(self):
        self.reservar()
        self.passo("entregar")
        sumido = self.sumir_inicio()
        comando = ("simular", "I1", "--versao", 2, "abandonar", "--prova", "parecer-7")
        self.recusa(GERAL, *comando)
        self.assertEqual(self.gravado(), sumido)
        self.assertEqual(self.passo("conferir")["estado"], "incerto")
        self.assertEqual(self.rodar(GERAL, *comando)["execucao"]["estado"], "abandonado")

    def test_nova_resposta_nao_altera_o_abandono_e_permite_outra_reserva(self):
        self.reservar()
        self.passo("entregar")
        self.sumir_inicio()
        self.passo("conferir")
        abandonada = self.passo("abandonar", "--prova", "parecer-7")
        self.rodar(LOJA, "responder", "I1", "--versao", 2, "--escolha", "verde")
        self.assertEqual(self.gravado()["execucoes"], [abandonada])
        self.rodar(GERAL, "simular", "I1", "--versao", 3, "reservar", "--autorizacao", "ordem-8")
        self.assertEqual([e["estado"] for e in self.gravado()["execucoes"]], ["abandonado", "reservado"])

    def test_conferir_aceite_revela_inicio_sumido_e_preserva_a_prova(self):
        self.reservar()
        self.passo("entregar")
        aceito = self.passo("aceitar", "--prova", "teste-42")
        self.assertEqual(self.passo("conferir"), aceito)
        self.sumir_inicio()
        self.assertEqual(self.passo("conferir", "--queda", "consulta"), aceito)
        self.assertEqual(self.passo("conferir"), dict(aceito, estado="incerto"))
