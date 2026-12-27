import json
import os
from unittest import mock

from scripts.test_crew import CrewCase

FRENTES = {"chief-atencao": ["home-atencao", "pagina"], "chief-x": ["home-x"]}


class FiltroCase(CrewCase):
    def setUp(self):
        super().setUp()
        self.filtro = self.crew.module("crew_filtro")
        os.makedirs(os.path.join(self.state, "_chief"), exist_ok=True)
        self.configurar(frentes=FRENTES, padrao="chief-atencao")
        self.relogio = 1_800_000_000.0
        self.patch(self.crew.time, "time", lambda: self.relogio)
        self.entregues = []
        self.patch(
            self.crew.module("crew_chefes"),
            "entregar_ao_colega",
            lambda quem, para, texto: self.entregues.append((para, texto)),
        )

    def patch(self, alvo, nome, valor):
        trocado = mock.patch.object(alvo, nome, valor)
        trocado.start()
        self.addCleanup(trocado.stop)

    def configurar(self, **dados):
        self.crew.write_text(os.path.join(self.state, "_chief", "filtro.json"), json.dumps(dados))

    def diz(self, texto, quem="home-x-posts", **campos):
        return self.filtro.filtrar(quem, texto, **campos)

    def frente_md(self, quem="home-x-posts"):
        with open(os.path.join(self.state, "_chief", quem + ".frente.md"), encoding="utf-8") as f:
            return f.read()


class TentandoFurar(FiltroCase):
    def test_sem_tipo_nao_sobe_fica_gravado_e_vai_ao_chefe_da_frente(self):
        self.assertEqual(self.diz("terminei os posts"), dict(motivo="sem tipo", para="chief-x"))
        self.assertIn("terminei os posts", self.frente_md())
        self.assertEqual(self.entregues, [("chief-x", "terminei os posts")])

    def test_tipo_inventado_nao_sobe(self):
        self.assertEqual(self.diz("olha isto", tipo="urgentissimo")["motivo"], "sem tipo")

    def test_o_texto_nao_vira_tipo(self):
        self.assertEqual(self.diz("risco: é urgente, decisão do dono")["motivo"], "sem tipo")

    def test_os_motivos_antigos_valem_como_tipo(self):
        self.assertIsNone(self.diz("SEM VOLTA home-repo#1 abc: apaga dados"))

    def test_o_mesmo_assunto_so_sobe_uma_vez(self):
        self.assertIsNone(self.diz("MESCLAR #7 pronta", tipo="merge"))
        self.assertEqual(self.diz("MESCLAR  #7 pronta", tipo="merge"), dict(motivo="repetida", para=None))

    def test_teto_por_frente_e_por_hora(self):
        self.assertIsNone(self.diz("um", tipo="resultado"))
        self.assertIsNone(self.diz("dois", tipo="decisao"))
        self.assertEqual(self.diz("três", quem="home-x-metricas", tipo="decisao")["motivo"], "teto da hora")
        self.assertIsNone(self.diz("outra frente", quem="home-atencao-a", tipo="decisao"))
        self.relogio += 3601
        self.assertIsNone(self.diz("quatro", tipo="decisao"))

    def test_risco_passa_por_cima_do_teto_e_so_para_se_for_igual_e_colado(self):
        self.diz("um", tipo="decisao")
        self.diz("dois", tipo="decisao")
        self.assertIsNone(self.diz("chave exposta", tipo="risco"))
        self.assertIsNone(self.diz("dinheiro saindo", tipo="risco"))
        self.assertEqual(self.diz("chave exposta", tipo="risco")["motivo"], "repetida")
        self.relogio += 16 * 60
        self.assertIsNone(self.diz("chave exposta", tipo="risco"))

    def test_o_urgente_segurado_pelo_teto_sobe_uma_vez_depois_de_15_min(self):
        for texto in ("um", "dois", "três"):
            self.diz(texto, tipo="decisao")
        ditos = []
        self.patch(self.crew.module("crew_chefes"), "escrever", lambda chefe, texto: ditos.append(texto))
        self.filtro.cobrar()
        self.assertEqual(ditos, [])
        self.relogio += 16 * 60
        self.filtro.cobrar()
        self.filtro.cobrar()
        self.assertEqual(len(ditos), 1)
        self.assertIn("três", ditos[0])

    def test_os_segurados_sobem_juntos_em_uma_mensagem(self):
        for texto in ("um", "dois", "três", "quatro"):
            self.diz(texto, tipo="decisao")
        ditos = []
        self.patch(self.crew.module("crew_chefes"), "escrever", lambda chefe, texto: ditos.append(texto))
        self.relogio += 16 * 60
        self.filtro.cobrar()
        self.assertEqual(len(ditos), 1)
        self.assertIn("quatro", ditos[0])

    def test_gravacao_que_falha_deixa_a_mensagem_subir(self):
        self.patch(self.filtro, "registrar", mock.Mock(side_effect=OSError("disco cheio")))
        self.assertIsNone(self.diz("sem tipo e sem disco"))

    def test_chefe_da_frente_fora_do_ar_nao_perde_o_texto(self):
        self.patch(
            self.crew.module("crew_chefes"), "entregar_ao_colega", mock.Mock(side_effect=OSError("painel morto"))
        )
        self.assertIsNone(self.diz("relato"))
        self.assertIn("relato", self.frente_md())

    def test_desligado_sem_filtro_json(self):
        os.remove(os.path.join(self.state, "_chief", "filtro.json"))
        self.assertIsNone(self.diz("qualquer coisa"))


class SemBuraco(FiltroCase):
    def test_urgente_sem_tipo_sobe_mesmo_com_o_teto_cheio(self):
        self.diz("um", tipo="decisao")
        self.diz("dois", tipo="decisao")
        self.assertIsNone(self.diz("o post das 11:00 não saiu", urgente=True))

    def test_segredo_ou_dado_exposto_sobe_sem_tipo_e_sem_urgente(self):
        for texto in (
            "SEGREDO no histórico público do PerpetualMiner",
            "a chave do Google vazou",
            "expostos no repositório os dados pessoais dele",
        ):
            self.assertIsNone(self.diz(texto, quem="pm-parte-paga"), texto)

    def test_negacao_nao_dispara(self):
        for texto in (
            "repo público criado, sem segredo",
            "a trava de vazamento barrou uma palavra",
            "nenhum token publicado",
        ):
            self.assertEqual(self.diz(texto)["motivo"], "sem tipo", texto)


class RecadoSemTipoComSinal(FiltroCase):
    def test_dinheiro_seguranca_dado_hora_e_dono_sobem_uma_vez(self):
        self.configurar(frentes=FRENTES, padrao="chief-atencao", teto_hora=99)
        for numero, texto in enumerate(
            (
                "a fatura venceu",
                "a conta foi bloqueada",
                "sumiram os dados",
                "o post sai às 11:00",
                "o dono espera resposta",
            )
        ):
            self.assertIsNone(self.diz(texto, quem="solto-%d" % numero, sinais=True), texto)
            self.assertEqual(self.diz(texto, quem="solto-%d" % numero, sinais=True)["motivo"], "repetida", texto)

    def test_com_o_teto_cheio_o_sinal_nao_se_perde(self):
        for texto in ("o dono quer um", "o dono quer dois", "o dono quer três"):
            self.diz(texto, sinais=True)
        ditos = []
        self.patch(self.crew.module("crew_chefes"), "escrever", lambda chefe, texto: ditos.append(texto))
        self.relogio += 16 * 60
        self.filtro.cobrar()
        self.assertIn("três", ditos[0])

    def test_recado_sem_sinal_segue_no_chefe_da_frente(self):
        self.assertEqual(self.diz("terminei a tabela", sinais=True)["motivo"], "sem tipo")


class DaPagina(FiltroCase):
    def test_saida_pelo_robo_nao_acorda_ninguem_nem_vira_fala_do_dono(self):
        um = "saiu da lista do dono: «Vídeo 3», ele respondeu: Saiu pelo robô: https://x.test/1"
        self.assertFalse(
            self.filtro.da_pagina("[mesa] novo na página do dono: %s || Ver tudo e pôr em dia: emdia" % um)
        )
        self.assertEqual(self.entregues, [])

    def test_robo_junto_de_fala_do_dono_nao_esconde_a_fala(self):
        um = "saiu da lista do dono: «Vídeo 3», ele respondeu: Saiu pelo robô"
        outro = "saiu da lista do dono: «Voto», ele respondeu: Opção B"
        self.assertTrue(
            self.filtro.da_pagina(
                "[mesa] novo na página do dono: %s || %s || Ver tudo e pôr em dia: emdia" % (um, outro)
            )
        )

    def aviso(self, linha):
        self.crew.module("crew_chief").avisar(None, linha)
        return self.told_chief()

    def test_rotina_vai_a_frente_uma_vez_e_nao_acorda(self):
        self.aviso("[mesa] os dados da página do dono estão em dia.")
        self.assertEqual(self.aviso("[mesa] os dados da página do dono estão em dia."), [])
        self.assertEqual([para for para, _ in self.entregues], ["chief-atencao"])

    def test_fala_do_dono_sobe_e_repetida_vira_uma(self):
        self.aviso("[mesa] (r-0123abc) o dono respondeu «Posso?» às 13:13: sim")
        linhas = self.aviso("[mesa] (r-9999fff) o dono respondeu «Posso?» às 13:13: sim")
        self.assertEqual(len(linhas), 1)

    def test_outra_resposta_do_dono_sobe_tambem(self):
        self.aviso("[mesa] (r-0123abc) o dono respondeu «Posso?»: sim")
        self.assertEqual(len(self.aviso("[mesa] (r-0123abc) o dono respondeu «Posso?»: não")), 2)

    def test_texto_do_dono_citado_por_rotina_nao_conta(self):
        self.assertEqual(self.aviso("[mesa] ALARME da página: " + "x" * 200 + " o dono respondeu"), [])


class Avisos(FiltroCase):
    def test_so_sobem_decisao_risco_e_travado(self):
        itens = [
            dict(kind="decision_needed", worker="home-x-posts", texto="D1 qual?"),
            dict(kind="pr_ready_merge", worker="home-x-posts", texto="#1 pronta"),
            dict(kind="question_for_chief", worker="chief-x", texto="P1 posso?"),
            dict(kind="question_for_chief", worker="home-x-posts", texto="P2 como?"),
            dict(kind="main_vermelha", worker="vigia", texto="main vermelha"),
        ]
        self.assertEqual(
            [i["texto"] for i in self.filtro.dos_avisos("chief", itens)], ["D1 qual?", "P1 posso?", "main vermelha"]
        )
        self.assertEqual([para for para, _ in self.entregues], ["chief-x", "chief-x"])

    def test_o_eco_da_decisao_que_o_proprio_chief_criou_nao_o_acorda(self):
        self.assertEqual(
            self.filtro.dos_avisos("chief", [dict(kind="decision_needed", worker="chief", texto="D1 qual?")]), []
        )
        self.assertEqual(self.entregues, [])


class TellChief(FiltroCase):
    def test_o_comando_diz_ao_remetente_que_nao_subiu(self):
        a = mock.Mock(message="terminei", tipo=None, assunto=None, urgente=False)
        with mock.patch.dict(os.environ, {"CREW_AGENT_NAME": "home-x-posts"}):
            resposta = self.crew.module("crew_conversa").tell(a)
        self.assertEqual((resposta["delivered"], resposta["para"], self.told_chief()), (False, "chief-x", []))
