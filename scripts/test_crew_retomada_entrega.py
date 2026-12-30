import contextlib
import io
import json
import types
import unittest
from unittest.mock import patch

from scripts.test_crew_retomada_auto import API, CREDITO, DISCO, REDE, TENTATIVAS_DA_API, Automatica, texto_da_hora
from scripts.test_crew_retomar import resposta


class MorteDoVigia(BaseException):
    pass


def recado(texto, papel="user"):
    return json.dumps(dict(type="message", message=dict(role=papel, content=[dict(type="text", text=texto)])))


class Entrega(Automatica):
    def setUp(self):
        super().setUp()
        self.conversa_do_worker()
        self.retomada = self.crew.module("crew_retomada")
        self.antes_do_envio = self.retomada.entregar
        self.entregar_de_verdade = self.crew.deliver_brief
        self.parar(API)

    def quebrar_entrega(self, erro):
        def falha(*args, **campos):
            raise erro

        self.retomada.entregar = falha

    def falhar_a_primeira(self):
        self.quebrar_entrega(self.crew.Fail("prompt", "Pi did not start"))
        self.rodar(2.1)
        self.retomada.entregar = self.antes_do_envio

    def voltas(self, quantas=4):
        for _ in range(quantas):
            self.rodar(31)

    def estado(self, **campos):
        with open(self.meta["state_file"], "w", encoding="utf-8") as f:
            json.dump(campos, f)

    def registro(self):
        return self.crew.file_state(self.auto.arquivo(self.meta))

    def esgotadas(self):
        return [linha for linha in self.told_chief() if "não funcionou depois" in linha]

    def ambiguas(self):
        return [linha for linha in self.told_chief() if "nada foi repetido" in linha]


class Confirmacao(Entrega):
    def sem_recibo(self, pane):
        self.estado(state="idle", turns=0)

    def test_timeout_no_painel_nao_repete_nem_dentro_do_envio_nem_em_outra_rodada(self):
        self.quando_receber = self.sem_recibo
        self.rodar(2.1)
        self.voltas()
        self.assertEqual(len(self.retomadas()), 1)
        self.assertEqual(len(self.ambiguas()), 1)
        self.assertEqual(self.registro()["causa"], "API fora")
        self.escrever("t-job", [recado(self.retomadas()[0])])
        self.voltas()
        self.assertNotIn("pendente", self.registro())
        self.assertEqual(len(self.retomadas()), 1)

    def test_so_marca_exata_nova_do_usuario_confirma(self):
        self.quando_receber = self.sem_recibo
        with patch.object(self.auto.entrega().secrets, "token_hex", return_value="22222222"):
            self.escrever("t-job", [recado("recibo 22222222"), recado("recibo 22222222abcd")])
            self.rodar(2.1)
        texto = self.retomadas()[0]
        self.escrever("t-job", [recado(texto, "assistant"), recado(texto.replace("22222222", "22222222abcd"))])
        self.voltas(1)
        self.assertIn("pendente", self.registro())
        self.escrever("t-job", [recado(texto)])
        self.voltas(1)
        self.assertNotIn("pendente", self.registro())

    def test_recibo_nao_libera_parada_anterior_nem_na_rodada_seguinte(self):
        antiga = self.crew.file_state(self.meta["state_file"])
        self.rodar(2.1)
        self.estado(**antiga)
        self.voltas()
        self.assertEqual(len(self.retomadas()), 1)
        self.parar(API)
        self.voltas(1)
        self.assertEqual(len(self.retomadas()), 2)

    def test_cancelamento_nao_ressuscita_ao_sumir_o_desfecho(self):
        self.falhar_a_primeira()
        self.estado(state="gone", turns=1, outcome=dict(type="aborted"))
        self.voltas(1)
        self.estado(state="gone", turns=0)
        self.voltas()
        self.assertEqual(self.retomadas(), [])


class Perda(Entrega):
    def test_falha_ao_entregar_depois_de_subir_o_pi_tenta_de_novo_com_a_mesma_causa(self):
        self.falhar_a_primeira()
        self.assertEqual(self.retomadas(), [])
        self.voltas()
        self.assertEqual(len(self.retomadas()), 1)
        self.assertIn("API fora", self.retomadas()[0])

    def test_a_nova_tentativa_respeita_a_espera(self):
        self.falhar_a_primeira()
        self.rodar(4)
        self.assertEqual(self.retomadas(), [])
        self.rodar(1.1)
        self.assertEqual(len(self.retomadas()), 1)

    def test_morte_entre_reabrir_e_entregar_nao_perde_o_pedido(self):
        self.quebrar_entrega(MorteDoVigia())
        with self.assertRaises(MorteDoVigia):
            self.rodar(2.1)
        self.retomada.entregar = self.antes_do_envio
        self.voltas()
        self.assertEqual(len(self.retomadas()), 1)
        self.assertIn("API fora", self.retomadas()[0])

    def test_controle_entrega_com_sucesso_uma_vez_so(self):
        self.rodar(2.1)
        self.voltas()
        self.assertEqual(len(self.retomadas()), 1)
        self.assertNotIn("pendente", self.registro())

    def test_resposta_perdida_depois_de_entregar_nao_duplica(self):
        def entrega_e_perde_a_resposta(*args, **campos):
            self.entregar_de_verdade(*args, **campos)
            raise self.crew.Fail("prompt", "herdr: timed out")

        self.crew.deliver_brief = entrega_e_perde_a_resposta
        self.rodar(2.1)
        self.voltas()
        self.assertEqual(len(self.retomadas()), 1)

    def test_recado_repetido_pelo_agente_nao_e_recibo(self):
        def so_o_agente_repete(meta, pane, wait, text=None, **opcoes):
            self.escrever("t-job", [recado(text, "assistant")])
            raise self.crew.Fail("prompt", "Pi did not start")

        self.crew.deliver_brief = so_o_agente_repete
        self.rodar(2.1)
        self.crew.deliver_brief = self.entregar_de_verdade
        self.voltas()
        self.assertEqual(self.retomadas(), [])
        self.assertEqual(len(self.ambiguas()), 1)
        self.assertIn("pendente", self.registro())

    def test_turno_anterior_a_tentativa_nao_e_recibo(self):
        self.falhar_a_primeira()
        self.estado(state="idle", turns=3, at="1970-01-01T00:00:00+00:00", outcome=None)
        self.voltas()
        self.assertEqual(len(self.retomadas()), 1)

    def test_turno_bom_depois_da_tentativa_encerra_a_pendencia(self):
        self.falhar_a_primeira()
        self.clock.now += 60
        self.voltar_bem()
        self.voltas()
        self.assertEqual((self.retomadas(), self.registro()), ([], {}))

    def test_pi_que_morre_antes_do_recado_volta_com_a_causa_da_parada(self):
        self.falhar_a_primeira()
        self.crew.module("crew_causa").vivo = lambda pid: False
        self.estado(state="idle", turns=0, pid=4242)
        self.voltas(1)
        self.assertEqual(len(self.retomadas()), 1)
        self.assertIn("API fora", self.retomadas()[0])

    def test_as_tentativas_do_mesmo_pedido_levam_o_mesmo_recibo(self):
        self.quebrar_entrega(self.crew.Fail("prompt", "Pi did not start"))
        self.rodar(2.1)
        primeiro = self.registro()["pendente"]["id"]
        self.voltas(1)
        self.assertEqual((self.registro()["tentativas"], self.registro()["pendente"]["id"]), (2, primeiro))

    def test_nao_reabre_um_pi_que_esta_trabalhando(self):
        self.falhar_a_primeira()
        self.estado(state="working", turns=0)
        abertos = dict(self.herdr.launched)
        self.voltas()
        self.assertEqual(self.herdr.launched, abertos)


class RespostaDoDono(Entrega):
    def dono_resolve(self):
        aberta = next(d for d in self.decisoes() if d["status"] == "open")
        self.crew.cmd_answer(types.SimpleNamespace(id=aberta["id"], answer="feito"))

    def test_cada_resposta_do_dono_comeca_uma_contagem_nova(self):
        for _ in range(self.auto.TENTATIVAS_COM_CONDICAO):
            self.parar(CREDITO)
            self.rodar(1)
            self.dono_resolve()
            self.parar(CREDITO)
            self.falhar_a_primeira()
        self.voltas(1)
        self.assertEqual(len(self.retomadas()), 1)

    def test_cada_resposta_do_dono_que_esgota_o_limite_avisa_o_chief(self):
        self.quebrar_entrega(self.crew.Fail("prompt", "Pi did not start"))
        for _ in range(2):
            self.parar(CREDITO)
            self.rodar(1)
            self.dono_resolve()
            self.parar(CREDITO)
            self.voltas(self.auto.TENTATIVAS_COM_CONDICAO + 2)
        self.assertEqual(len(self.esgotadas()), 2)


class RecursoQueFaltaDeNovo(Entrega):
    def test_sem_disco_a_nova_tentativa_espera_sem_gastar_a_contagem(self):
        self.parar(DISCO)
        self.disco(50)
        self.falhar_a_primeira()
        self.disco(3)
        self.voltas()
        self.assertEqual((self.registro()["tentativas"], self.retomadas()), (1, []))
        self.disco(50)
        self.voltas(1)
        self.assertEqual(len(self.retomadas()), 1)

    def test_sem_rede_a_nova_tentativa_espera_sem_gastar_a_contagem(self):
        self.parar(REDE)
        self.rede = True
        self.falhar_a_primeira()
        self.rede = False
        self.voltas()
        self.assertEqual((self.registro()["tentativas"], self.retomadas()), (1, []))
        self.rede = True
        self.voltas(1)
        self.assertEqual(len(self.retomadas()), 1)


class ParadaNova(Entrega):
    def test_parada_do_dono_depois_da_tentativa_vira_decisao(self):
        self.falhar_a_primeira()
        self.parar(CREDITO)
        self.voltas(1)
        self.assertEqual((len(self.decisoes()), self.retomadas()), (1, []))

    def test_parada_do_dono_depois_do_limite_vira_decisao(self):
        self.quebrar_entrega(self.crew.Fail("prompt", "Pi did not start"))
        self.voltas(len(TENTATIVAS_DA_API) + 1)
        self.parar(CREDITO)
        self.voltas(1)
        self.assertEqual(len(self.decisoes()), 1)

    def test_a_mesma_causa_de_novo_conserva_a_contagem(self):
        self.falhar_a_primeira()
        self.parar(API)
        self.voltas(1)
        self.assertEqual((len(self.retomadas()), self.registro()["tentativas"]), (1, 2))

    def parar_em(self, segundos_da_tentativa):
        em = self.registro()["pendente"]["em"]
        self.estado(state="idle", turns=1, at=texto_da_hora(em + segundos_da_tentativa), outcome=CREDITO)
        self.rodar(1)
        return len(self.decisoes())

    def test_so_a_parada_a_partir_da_tentativa_conta_como_nova(self):
        self.falhar_a_primeira()
        self.assertEqual([self.parar_em(-1), self.parar_em(0)], [0, 1])


class Ambigua(Entrega):
    def setUp(self):
        super().setUp()
        with open(self.arquivo("t-job"), "w", encoding="utf-8"):
            pass

    def falhar_a_primeira(self):
        with patch.object(self.crew, "deliver_brief", side_effect=self.crew.Fail("prompt", "timeout")):
            self.rodar(2.1)

    def test_sem_historico_para_conferir_conserva_a_pendencia_e_avisa_uma_vez(self):
        self.falhar_a_primeira()
        abertos = dict(self.herdr.launched)
        self.voltas()
        self.assertEqual((self.herdr.launched, self.retomadas()), (abertos, []))
        self.assertEqual(len(self.ambiguas()), 1)
        registro = self.registro()
        self.assertEqual((registro["causa"], registro["tentativas"]), ("API fora", 1))
        self.assertTrue(registro["pendente"]["enviada"])

    def test_morte_antes_do_envio_repete_mesmo_sem_historico(self):
        subir = self.herdr.handlers[("pane", "run")]

        def morre(*args):
            self.herdr.handlers[("pane", "run")] = subir
            raise MorteDoVigia

        self.herdr.handlers[("pane", "run")] = morre
        with self.assertRaises(MorteDoVigia):
            self.rodar(2.1)
        self.voltas(1)
        self.assertEqual(len(self.retomadas()), 1)

    def test_o_recibo_que_chega_depois_encerra_a_pendencia(self):
        self.falhar_a_primeira()
        marca = self.crew.module("crew_retomada_entrega").marca(self.registro()["pendente"])
        self.escrever("t-job", [recado(marca), resposta("stop")])
        self.rodar(1)
        self.assertNotIn("pendente", self.registro())


class LimiteECancelamento(Entrega):
    def test_entrega_que_sempre_falha_para_no_limite_e_avisa_o_chief_uma_vez(self):
        self.quebrar_entrega(self.crew.Fail("prompt", "Pi did not start"))
        self.voltas(len(TENTATIVAS_DA_API) + 4)
        self.assertEqual(self.herdr.next_pane, len(TENTATIVAS_DA_API))
        self.assertEqual(len(self.esgotadas()), 1)

    def test_interrompido_nao_e_reaberto(self):
        self.falhar_a_primeira()
        self.parar(dict(type="aborted"))
        self.voltas()
        self.assertEqual(self.retomadas(), [])

    def sair_do_pi(self, desfecho):
        self.estado(state="gone", turns=1, at=texto_da_hora(self.clock.now), outcome=desfecho)

    def test_interrompido_que_depois_sai_do_pi_nao_e_reaberto(self):
        self.falhar_a_primeira()
        abertos = dict(self.herdr.launched)
        self.sair_do_pi(dict(type="aborted", message=""))
        self.voltas()
        self.assertEqual((self.herdr.launched, self.retomadas()), (abertos, []))

    def test_fechar_o_painel_sem_interromper_cancela_o_pedido_nao_enviado(self):
        self.falhar_a_primeira()
        abertos = dict(self.herdr.launched)
        self.sair_do_pi(None)
        self.voltas(1)
        self.assertEqual(self.retomadas(), [])
        self.assertNotIn("pendente", self.registro())
        self.herdr.write_state(self.crew.read_meta("t-job")["pane"], "idle", 0)
        self.voltas()
        self.assertEqual((self.herdr.launched, self.retomadas()), (abertos, []))

    def test_saida_sem_desfecho_nao_prova_que_a_mensagem_se_perdeu(self):
        with patch.object(self.crew, "deliver_brief", side_effect=self.crew.Fail("prompt", "timeout")):
            self.rodar(2.1)
        self.sair_do_pi(None)
        self.voltas()
        self.assertEqual(self.retomadas(), [])
        self.assertTrue(self.registro()["pendente"]["enviada"])
        self.assertEqual(self.registro()["causa"], "API fora")
        self.assertEqual(len(self.ambiguas()), 1)

    def test_fechar_apaga_o_pedido_e_a_contagem(self):
        self.falhar_a_primeira()
        with contextlib.redirect_stdout(io.StringIO()):
            self.crew.cmd_close(types.SimpleNamespace(name="t-job", force=True))
        self.assertEqual(self.registro(), {})
        self.voltas()
        self.assertEqual(self.retomadas(), [])

    def test_retomar_a_mao_leva_a_causa_guardada(self):
        self.falhar_a_primeira()
        self.assertEqual(self.retomar()["causa"], "API fora")
        self.assertIn("API fora", self.retomadas()[0])
        self.voltas()
        self.assertEqual(len(self.retomadas()), 1)


if __name__ == "__main__":
    unittest.main()
