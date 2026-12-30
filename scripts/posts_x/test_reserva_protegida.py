import json
import unittest
from datetime import datetime, timedelta
from unittest import mock

from scripts.posts_x import app, destino, marcar, marcas_do_robo, revisar, robo_pc, saiu, toque
from scripts.posts_x.test_robo_pelo_app import SAIU, USANDO, ComRobo

FRASE = "O Robô tem um post reservado para as .* derrubaria a reserva"
OUTRO = "um segundo post, com outro texto, so para ocupar a reserva do robo"


class ReservaProtegida(ComRobo):
    def setUp(self):
        super().setUp()
        self.outro_post(OUTRO)

    def reservar(self, minutos, numero="b"):
        quando = marcar.agora_no_fuso(self.pasta) + timedelta(minutes=minutos)
        self.pedir("agendar", id=numero, caminho="site", dia=f"{quando:%Y-%m-%d}", hora=f"{quando:%H:%M}")

    def anotar_na_reserva(self, **ficha):
        fichas = marcas_do_robo.ler(self.pasta)
        fichas["b"] |= ficha
        (self.pasta / marcas_do_robo.ESTADO).write_text(json.dumps(fichas), encoding="utf-8")

    def saiu_ha(self, minutos):
        quando = marcar.agora_no_fuso(self.pasta) - timedelta(minutes=minutos)
        saiu.anotar_na_mao(self.pasta, quando.isoformat(), "um texto que ja tinha saido antes", None)

    def fica_de_fora(self, caminho):
        self.recusa(FRASE, "agora", caminho=caminho)
        self.assertEqual((self.dados()["agenda"], self.lancados), (None, []))
        self.assertEqual(list(marcas_do_robo.ler(self.pasta)), ["b"])

    def test_api_na_hora_perto_de_uma_reserva_e_recusada(self):
        self.reservar(10)
        self.fica_de_fora("api")

    def test_robo_na_hora_perto_de_uma_reserva_e_recusado(self):
        self.reservar(10)
        self.fica_de_fora("site")

    def test_reserva_que_ja_esta_disparando_tambem_segura(self):
        self.reservar(1)
        for fase in ("esperando", "chamando"):
            agora = marcar.agora_no_fuso(self.pasta).isoformat()
            self.anotar_na_reserva(fase=fase, desde=agora, chamada=agora, motivo="")
            self.fica_de_fora("api")

    def test_envio_que_ficaria_na_fila_ate_perto_da_reserva_e_recusado(self):
        self.saiu_ha(5)
        self.reservar(40)
        self.fica_de_fora("api")

    def test_reserva_longe_nao_segura(self):
        self.reservar(90)
        self.assertTrue(self.pedir("agora", caminho="api")["publicado"])

    def test_reserva_cancelada_nao_segura(self):
        self.reservar(10)
        self.pedir("tirar", id="b")
        self.assertTrue(self.pedir("agora", caminho="api")["publicado"])

    def test_o_proprio_post_reservado_pode_sair_na_hora(self):
        self.reservar(10, numero="a")
        self.assertTrue(self.pedir("agora", caminho="api")["publicado"])
        self.assertEqual(marcas_do_robo.ler(self.pasta), {})

    def test_pagina_postar_tambem_recusa(self):
        self.reservar(10)
        tela = self.dados()
        campos = {"id": "a", "caminho": "api", "versao": str(tela["versao"]), "selo": tela["selo"], "hora": ""}
        with self.assertRaisesRegex(revisar.Recusa, FRASE):
            toque.tocar(self.pasta, campos, self.caminhos())
        self.assertEqual((self.enviados(), app.dados(self.pasta)["posts"][0]["agenda"]), ([], None))


class ThreadSemProva(ComRobo):
    def setUp(self):
        super().setUp()
        self.avisos = []
        remendo = mock.patch.object(robo_pc, "_avisar", lambda _, aviso: self.avisos.append(aviso))
        remendo.start()
        self.addCleanup(remendo.stop)

    def tirar_a_prova(self):
        (self.pasta / destino.PROVA_DE_THREAD).unlink()

    def na_hora(self, numero="a"):
        quando = datetime.fromisoformat(marcas_do_robo.ler(self.pasta)[numero]["quando"])
        with mock.patch.object(robo_pc, "_agora", lambda: quando + timedelta(seconds=1)):
            robo_pc.vigiar(self.pasta)
            robo_pc.rodar(self.pasta, numero, intervalo=0)
            return self.dados(numero)["robo"]

    def nao_saiu(self, robo, chamadas=0):
        self.assertEqual((robo["estado"], len(self.chamadas())), ("nao_saiu", chamadas))
        self.assertIn("ainda não posta thread", robo["frase"])
        self.assertNotIn("Nada foi marcado", robo["frase"])
        self.assertIn("AVISE O DONO", self.avisos[-1])
        self.assertIn("ainda não posta thread", self.avisos[-1])
        self.assertEqual((self.dados()["estado"], self.dados()["agenda"]), ("aprovado", None))

    def test_thread_reservada_nao_sai_se_a_prova_sumir(self):
        self.marcar_robo()
        self.tirar_a_prova()
        self.nao_saiu(self.na_hora())

    def test_postar_agora_nao_sai_se_a_prova_sumir_antes_da_execucao(self):
        self.tocar()
        self.tirar_a_prova()
        self.nao_saiu(self.rodar())

    def test_prova_que_some_enquanto_espera_a_vps_segura_a_thread(self):
        self.responde(USANDO, SAIU)
        self.tocar()
        relogio = mock.Mock(sleep=lambda _: self.tirar_a_prova())
        with mock.patch.object(robo_pc, "time", relogio):
            self.nao_saiu(self.rodar(), chamadas=1)

    def test_post_simples_reservado_sai_sem_a_prova(self):
        self.outro_post(OUTRO)
        self.marcar_robo(id="b")
        self.tirar_a_prova()
        self.assertEqual((self.na_hora("b")["estado"], len(self.chamadas())), ("saiu", 1))


if __name__ == "__main__":
    unittest.main()
