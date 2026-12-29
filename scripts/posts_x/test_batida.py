import unittest
from datetime import timedelta
from unittest import mock

from scripts.posts_x import __main__ as linha_de_comando
from scripts.posts_x import agenda, batida, fila, item, marcar, publicar, saiu, test_publicar, toque
from scripts.posts_x.caminho import NaoPublicou
from scripts.posts_x.test_redes import AGORA, MINUTO, ComRedes

SEGUNDO = timedelta(seconds=1)


class Batida(ComRedes):
    def bater(self, ate, desde=0):
        inteiras = []
        for minuto in range(desde, ate + 1):
            if batida.e_hora(self.pasta, AGORA + minuto * MINUTO):
                inteiras.append(minuto)
                self.rodar(minuto)
        return inteiras

    def test_sem_post_na_hora_roda_so_a_cada_cinco_minutos(self):
        self.assertEqual(self.bater(12), [0, 5, 10])

    def test_marcado_sai_no_primeiro_minuto_em_cada_rede(self):
        self.ligar(*item.REDES)
        self.por(*item.REDES, quando=AGORA + 7 * MINUTO)
        self.assertEqual(self.bater(6), [0, 5])
        self.assertEqual([self.no_ar(rede) for rede in item.REDES], [[]] * len(item.REDES))
        self.assertEqual(self.bater(30, desde=7), [7, 12, 17, 22, 27])
        self.assertEqual([len(self.no_ar(rede)) for rede in item.REDES], [1] * len(item.REDES))

    def test_hora_quebrada_espera_menos_de_um_minuto(self):
        self.por("tiktok", quando=AGORA + 90 * SEGUNDO)
        self.assertEqual(self.bater(3), [0, 2])

    def test_sim_dado_depois_da_hora_nao_espera_cinco_minutos(self):
        numero = self.por("tiktok", quando=AGORA - MINUTO, sim=False)
        self.assertEqual(self.bater(1), [0])
        self.votar(f"{numero}: Aprovar", AGORA + 90 * SEGUNDO)
        self.assertEqual(self.bater(4, desde=2), [2])

    def test_rascunho_na_hora_nao_acorda_nada(self):
        self.por("tiktok", quando=AGORA + 2 * MINUTO, sim=False)
        self.assertEqual(self.bater(4), [0])

    def test_subida_que_falha_nao_e_repetida_a_cada_minuto(self):
        self.ligar("youtube")
        self.por("youtube", quando=AGORA + 7 * MINUTO)
        with mock.patch.object(self.redes["youtube"], "subir", side_effect=OSError("caiu")) as subir:
            self.bater(60)
        self.assertLessEqual(subir.call_count, 13)
        self.assertEqual(self.no_ar("youtube"), [])

    def test_recusa_avisa_uma_vez(self):
        self.ligar("tiktok")
        self.por("tiktok", quando=AGORA + 2 * MINUTO)
        avisos = []
        with mock.patch.object(self.redes["tiktok"], "subir", side_effect=NaoPublicou("recusado")):
            for minuto in range(20):
                if batida.e_hora(self.pasta, AGORA + minuto * MINUTO):
                    avisos += self.rodar(minuto)
        self.assertEqual(len([aviso for aviso in avisos if "recusado" in aviso]), 1)

    def test_folga_de_trinta_segundos_na_rodada_inteira(self):
        for passou, roda in ((269, False), (270, True), (299, True)):
            with self.subTest(passou):
                (self.pasta / batida.ARQUIVO).unlink(missing_ok=True)
                self.assertTrue(batida.e_hora(self.pasta, AGORA))
                self.assertEqual(batida.e_hora(self.pasta, AGORA + passou * SEGUNDO), roda)

    def test_espaco_de_uma_rede_nao_atrasa_a_outra(self):
        self.ligar("tiktok", "facebook")
        self.por("tiktok", quando=AGORA)
        self.assertEqual(self.bater(0), [0])
        self.por("facebook", quando=AGORA + 2 * MINUTO)
        self.assertEqual(self.bater(3, desde=1), [2])
        self.assertEqual(len(self.no_ar("facebook")), 1)

    def test_espaco_do_x_nao_atrasa_outra_rede(self):
        self.ligar("tiktok")
        saiu.anotar_na_mao(self.pasta, AGORA.isoformat(), "outro", None)
        self.por("tiktok", quando=AGORA + 2 * MINUTO)
        self.assertEqual(self.bater(3), [0, 2])
        self.assertEqual(len(self.no_ar("tiktok")), 1)

    def test_relogio_que_volta_ou_marca_estragada_roda(self):
        self.bater(0)
        self.assertTrue(batida.e_hora(self.pasta, AGORA - MINUTO))
        (self.pasta / batida.ARQUIVO).write_text("{quebrado")
        self.assertTrue(batida.e_hora(self.pasta, AGORA))

    def test_batida_sem_fuso_roda_e_regrava_com_fuso(self):
        arquivo = self.pasta / batida.ARQUIVO
        arquivo.write_text('{"quando":"2027-01-11T12:00:00"}', encoding="utf-8")
        self.assertTrue(batida.e_hora(self.pasta, AGORA))
        self.assertFalse(batida.e_hora(self.pasta, AGORA + MINUTO))
        self.assertTrue(batida.e_hora(self.pasta, AGORA + 5 * MINUTO))

    def test_fila_estragada_nao_avisa_a_cada_minuto(self):
        (self.pasta / "fila.json").write_text("{quebrado")
        self.assertEqual(
            [batida.e_hora(self.pasta, AGORA + minuto * MINUTO) for minuto in range(6)],
            [True, False, False, False, False, True],
        )


class NoX(test_publicar.Base):
    def marcar(self, *marcados):
        inicio = test_publicar.AGORA
        estado = fila.ler(self.pasta)
        for minuto, texto in marcados:
            pedido = {"quando": (inicio + minuto * MINUTO).isoformat(), "partes": [texto], "origem": "aberta"}
            post = fila.incluir(estado, pedido, self.pasta, inicio - MINUTO)
            self.assertEqual(fila.aprovar(post, post["partes"], self.pasta, inicio - MINUTO), "")
        fila.gravar(estado, self.pasta)

    def minuto_em_que_saiu(self, ate, segundos_da_primeira):
        saidas = {}
        for minuto in range(ate + 1):
            agora = test_publicar.AGORA + minuto * MINUTO + (1 if minuto else segundos_da_primeira) * SEGUNDO
            if batida.e_hora(self.pasta, agora):
                self.rodar(agora)
            saidas.setdefault(len(self.x.no_ar), minuto)
        return saidas

    def test_marcado_trinta_minutos_depois_do_outro_nao_espera_mais_cinco(self):
        self.marcar((0, "um"), (30, "dois"))
        self.assertEqual(self.minuto_em_que_saiu(36, 3), {1: 0, 2: 31})

    def test_espaco_conta_da_ultima_saida_e_nao_da_primeira(self):
        self.marcar((0, "um"), (40, "dois"), (52, "tres"))
        self.assertEqual(self.minuto_em_que_saiu(73, 3), {1: 0, 2: 40, 3: 70})

    def test_sim_dado_depois_da_hora_sai_no_minuto_seguinte(self):
        inicio = test_publicar.AGORA
        numero = self.por("um", aprovado=False)
        self.assertEqual(self.minuto_em_que_saiu(1, 0), {0: 0})
        self.mexer(lambda e: fila.aprovar(fila.achar(e, numero), ["um"], self.pasta, inicio + MINUTO + 30 * SEGUNDO))
        self.assertTrue(batida.e_hora(self.pasta, inicio + 2 * MINUTO))
        self.rodar(inicio + 2 * MINUTO)
        self.assertEqual(len(self.x.no_ar), 1)

    def test_espaco_do_que_saiu_a_mao_tambem_acorda(self):
        saiu.anotar_na_mao(self.pasta, (test_publicar.AGORA - 28 * MINUTO).isoformat(), "outro", None)
        self.marcar((1, "um"))
        self.assertEqual(self.minuto_em_que_saiu(4, 0), {0: 0, 1: 2})

    def test_espaco_acaba_no_mesmo_segundo_para_a_batida_e_para_o_publicador(self):
        self.marcar((0, "um"), (29, "dois"))
        inicio = test_publicar.AGORA
        self.assertTrue(batida.e_hora(self.pasta, inicio))
        self.rodar(inicio)
        fim = inicio + publicar.ESPACO
        for segundos, acorda, quantos in ((-60, True, 1), (-1, False, 1), (0, True, 2)):
            agora = fim + segundos * SEGUNDO
            self.assertEqual(batida.e_hora(self.pasta, agora), acorda, segundos)
            self.rodar(agora)
            self.assertEqual(len(self.x.no_ar), quantos, segundos)

    def test_o_que_nao_saiu_e_a_thread_pela_metade_nao_esperam_o_espaco(self):
        inicio = test_publicar.AGORA
        for situacao, enviados, acorda in (("nao_saiu", [], True), ("saiu", [], False), ("saiu", ["1"], True)):
            with self.subTest(situacao=situacao, enviados=enviados):
                post = {"id": "b", "estado": "aprovado", "quando": (inicio + MINUTO).isoformat(), "enviados": enviados}
                saida = {"post": "a", "quando": inicio.isoformat(), "situacao": situacao}
                fila.gravar({"posts": [post], "registro": [saida]}, self.pasta)
                (self.pasta / batida.ARQUIVO).unlink(missing_ok=True)
                self.assertTrue(batida.e_hora(self.pasta, inicio))
                self.assertEqual(batida.e_hora(self.pasta, inicio + MINUTO), acorda)

    def test_batida_repetida_e_rodada_seguinte_nao_duplicam_o_marcado(self):
        inicio = test_publicar.AGORA
        pedido = {"quando": (inicio + 90 * SEGUNDO).isoformat(), "partes": ["um"], "origem": "aberta"}
        estado = fila.ler(self.pasta)
        post = fila.incluir(estado, pedido, self.pasta, inicio)
        self.assertEqual(fila.aprovar(post, post["partes"], self.pasta, inicio), "")
        fila.gravar(estado, self.pasta)
        for minuto, acorda, quantos in ((0, True, 0), (1, False, 0), (2, True, 1), (2, False, 1), (7, True, 1)):
            agora = inicio + minuto * MINUTO
            rodar = batida.e_hora(self.pasta, agora)
            self.assertEqual(rodar, acorda, minuto)
            if rodar:
                self.rodar(agora)
            self.assertEqual(len(self.x.no_ar), quantos, minuto)


class Comando(ComRedes):
    def test_a_tela_diz_o_ritmo_do_relogio(self):
        ficha = {"estado": "marcado", "hora": "13:00", "no_ar": 0, "aviso": ""}
        with mock.patch.object(marcar, "agenda_de", return_value=ficha):
            self.assertIn(
                "Marcado para as 13:00. O relógio confere a hora a cada minuto", toque._resultado(self.pasta, "a")
            )

    def publicar(self, *campos):
        with (
            mock.patch.object(fila, "PASTA", self.pasta),
            mock.patch("scripts.posts_x.publicar.rodar", return_value=[]) as rodou,
            mock.patch("scripts.posts_x.conferir.pendentes", return_value=[]),
            mock.patch("scripts.posts_x.redes.rodar", return_value=[]),
        ):
            linha_de_comando.main(["publicar", *campos])
        return rodou.call_count

    def test_so_o_relogio_pula_a_rodada(self):
        self.assertEqual([self.publicar("--relogio"), self.publicar("--relogio"), self.publicar()], [1, 0, 1])

    def test_unidades_batem_a_cada_minuto(self):
        unidades = dict(agenda.unidades())
        self.assertIn("OnCalendar=*-*-* *:*:00\nAccuracySec=1s\n", unidades["posts-x-publicar.timer"])
        self.assertIn("scripts.posts_x publicar --relogio\n", unidades["posts-x-publicar.service"])
        sininho = dict(agenda.unidades(horarios=agenda.SININHO))["posts-x-sininho.service"]
        self.assertIn("scripts.posts_x sininho\n", sininho)


del ComRedes

if __name__ == "__main__":
    unittest.main()
