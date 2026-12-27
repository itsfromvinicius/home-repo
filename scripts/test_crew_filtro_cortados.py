import datetime

from scripts.test_crew_filtro import FiltroCase


class Cortados(FiltroCase):
    def cheio(self):
        self.diz("um", tipo="decisao")
        self.diz("dois", tipo="decisao")

    def passa_na_hora(self, *textos):
        self.cheio()
        for texto in textos:
            self.assertIsNone(self.diz(texto, sinais=True), texto)

    def sobe_ou_cobra(self, *textos):
        for texto in textos:
            self.relogio += 3601
            self.assertIsNone(self.diz(texto, sinais=True), texto)

    def test_urgente_e_responda_ja_passam_o_teto(self):
        self.passa_na_hora(
            "URGENTE, decide o post agora",
            "[confere] URGENTE: o nome antigo já é de outra conta",
            "um ponto, responda já: preciso aceitar os termos",
            "Responda até amanhã se quer o ensaio",
            "PRECISA DELE: o computador ligado na hora do post",
        )

    def test_o_que_nao_volta_sozinho_passa_o_teto(self):
        self.passa_na_hora("se a máquina reiniciar, o navegador do robô não volta sozinho")

    def test_motivo_depois_do_nome_da_frente_vale(self):
        self.sobe_ou_cobra(
            "[confere-prs] PROBLEMA #701: o merge deixa as outras vermelhas",
            "coletor-audio: PROBLEMA sininho: a trava recusa a segunda conferência",
            "De home-tela: SEM VOLTA amanhã cedo",
            "[x] [y] DECISÃO DO DONO sobre o nome",
        )

    def test_sinais_de_que_falta_o_sim(self):
        self.sobe_ou_cobra(
            "#629 em conflito. DECISÃO SUA: encerrar a conferência",
            "PR consertada. Só você destrava",
            "tudo pronto, falta só o seu aviso",
            "falta só o seu ok",
            "a PR está aberta; falta só você mesclar",
            "Preciso de duas respostas suas: sim ou não",
            "Os repositórios agora são seus",
            "O crew não me aceita como chefe",
            "esperando o sim dele",
            "(2º toque: «pode juntar»)",
            "já que ele aprovou, ele pode gravar",
            "retorno pedido por ele",
            "o retorno que faltava a ele",
            "quer que eu mude? autorizas?",
            "aceita?",
            "não marque a troca",
            "confirme o horário antes de ligar",
            "posso fazer 4 chamadas pagas para ouvir o áudio?",
            "o que fazer com os dois repositórios públicos",
            "README para você ler",
            "o post das 11:00 está desarmado",
            "pelo computador este post não vai sair no horário",
            "a regra barra os posts do dia",
        )

    def test_nao_mesclar_passa_o_teto(self):
        self.passa_na_hora(
            "NÃO mesclar home-repo#721 nesse head",
            "a primeira rodada reprovou: NÃO MESCLE a #683",
            "segure e NÃO ligue o head c092",
        )

    def test_robo_sem_acento_e_falha_de_post(self):
        self.passa_na_hora("thread pelo robo falhou no primeiro teste, nada saiu")

    def test_prazo_que_venceria_na_espera_passa_o_teto(self):
        perto = datetime.datetime.fromtimestamp(self.relogio + 7 * 60).strftime("%H:%M")
        longe = datetime.datetime.fromtimestamp(self.relogio + 90 * 60).strftime("%H:%M")
        self.cheio()
        self.assertEqual(self.diz("o navegador fica livre até %s" % longe, sinais=True)["motivo"], "teto da hora")
        self.assertIsNone(self.diz("o ensaio só cabe se terminar até %s" % perto, sinais=True))

    def test_o_segurado_sobe_inteiro(self):
        ditos = []
        self.patch(self.crew.module("crew_chefes"), "escrever", lambda chefe, texto: ditos.append(texto))
        longo = "DECISÃO DO DONO " + "explicação " * 200 + "a recomendação é voltar"
        self.cheio()
        self.diz(longo)
        self.relogio += 16 * 60
        self.filtro.cobrar()
        self.assertIn("a recomendação é voltar", ditos[0])


class SegundaRevisao(FiltroCase):
    def cheio(self):
        self.diz("um", tipo="decisao")
        self.diz("dois", tipo="decisao")

    def passa_o_teto(self, *textos):
        self.cheio()
        for texto in textos:
            self.assertIsNone(self.diz(texto, sinais=True), texto)

    def tem_sinal(self, *textos):
        self.cheio()
        for texto in textos:
            self.assertEqual(self.diz(texto, sinais=True)["motivo"], "teto da hora", texto)

    def test_a_pergunta_e_lida_inteira_e_sai_curta(self):
        longa = "Ensaio passou " + "sem mudar nada " * 10 + "Pedido para o dono: dois sins"
        self.patch(self.crew, "decisions", lambda: {"P9": dict(question=longa)})
        item = dict(kind="question_for_chief", worker="home-x-posts", texto="pergunta P9 «Ensaio…»")
        self.cheio()
        itens = [dict(item, pedido=["P", "9"])]
        self.filtro.dos_avisos("chief", itens)
        ultima = self.filtro.historia()[-1]
        self.assertEqual((ultima["tipo"], ultima["texto"]), ("sinal", item["texto"]))

    def test_veto_sem_maiusculas_sem_acento_e_precisa_mudar(self):
        self.passa_o_teto(
            "0.4.59: NAO publique ainda",
            "FINDINGS; não mesclar ainda. Duas altas",
            "#315: PRECISA MUDAR. O CLEAN é de um commit antigo",
        )

    def test_veto_de_juntar_sozinho(self):
        self.passa_o_teto("NÃO junte a #9")

    def test_pergunta_de_posso_e_dado_que_abre_sem_login(self):
        self.tem_sinal(
            "Posso ligar sem WhatsApp quando revisão e CI passarem?",
            "os 2 commits antigos ainda abrem sem login",
            "Pedido pronto, NÃO enviado",
        )

    def test_cada_sinal_vale_sozinho(self):
        self.tem_sinal(
            "faltam suas respostas",
            "é o toque dele",
            "ele aprovou",
            "pode gravar",
            "falta você",
        )

    def test_o_que_so_ele_faz_no_aparelho_e_sinal(self):
        self.tem_sinal(
            "precisa do CELULAR dele e do código",
            "Toque exato: entrar na conta e não fechar",
            "ele aponta a câmera",
            "pedi que ele decida",
            "me diga 'trava' que eu crio",
        )

    def test_codigo_na_tela_agora_passa_o_teto(self):
        self.passa_o_teto("QR NA TELA AGORA, grave o vídeo")

    def test_roda_as_tantas_conta_como_prazo_ate_depois_da_meia_noite(self):
        self.relogio = datetime.datetime(2027, 1, 1, 23, 55).timestamp()
        self.passa_o_teto("v0 roda 00:05", "o robô sai às 00:06")
        self.assertIsNotNone(self.diz("v0 roda 23:00", sinais=True))

    def test_duas_assinaturas_antes_do_motivo(self):
        self.assertIsNone(self.diz("coletor-audio: [frente] PROBLEMA na trava", sinais=True))
        self.assertEqual(self.filtro.historia()[-1]["tipo"], "travado")

    def test_sinal_vale_em_aviso_marcado_como_resultado(self):
        self.diz("pronto, ele aprovou", tipo="resultado", sinais=True)
        self.assertEqual(self.filtro.historia()[-1]["tipo"], "sinal")

    def test_teto_zero_junta_tudo_que_nao_e_risco_num_lote(self):
        self.configurar(frentes={}, teto_hora=0)
        ditos = []
        self.patch(self.crew.module("crew_chefes"), "escrever", lambda chefe, texto: ditos.append(texto))
        self.assertEqual(self.diz("terminei", tipo="resultado")["motivo"], "teto da hora")
        self.assertEqual(self.diz("qual nome?", tipo="decisao")["motivo"], "teto da hora")
        self.assertIsNone(self.diz("URGENTE: post agora", sinais=True))
        self.relogio += 16 * 60
        self.filtro.cobrar()
        self.assertEqual(len(ditos), 1)
        self.assertIn("terminei", ditos[0])
        self.assertIn("qual nome?", ditos[0])


class PerguntaNoTerminal(FiltroCase):
    def test_alarme_de_pergunta_feita_so_no_terminal_sobe(self):
        linha = (
            "[mesa] ALARME da página: 1 coisas velhas na página do dono: a pergunta das 12:46 "
            "foi feita só no terminal, sem botão na página: Posso publicar? Ver tudo: emdia"
        )
        self.assertTrue(self.filtro.da_pagina(linha))
