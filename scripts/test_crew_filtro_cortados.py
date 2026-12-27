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


class PerguntaNoTerminal(FiltroCase):
    def test_alarme_de_pergunta_feita_so_no_terminal_sobe(self):
        linha = (
            "[mesa] ALARME da página: 1 coisas velhas na página do dono: a pergunta das 12:46 "
            "foi feita só no terminal, sem botão na página: Posso publicar? Ver tudo: emdia"
        )
        self.assertTrue(self.filtro.da_pagina(linha))
