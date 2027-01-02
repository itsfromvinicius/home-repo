import datetime
import json
import threading
import unittest
from unittest import mock

from scripts.test_crew_volta import ESTRANHO, ROBO, VoltaCase

SEM_MOTIVO = "Parou, e a Fábrica ainda não disse por quê."
PRECISA = "Você precisa fazer algo."
NAO_PRECISA = "Você não precisa fazer nada."


class NaoTerminou(VoltaCase):
    def item(self, nome):
        aberto = self.painel().split('id="aberto"')[1].split("</section>")[0]
        return next(parte for parte in aberto.split("<li>")[1:] if nome in parte)

    def confere(self, nome, motivo, precisa):
        item = self.item(nome)
        self.assertIn(motivo, item)
        self.assertIn(precisa, item)

    def test_topo_leva_a_lista_e_as_decisoes_sem_repetir_a_pergunta(self):
        self.pedido()
        self.perguntar("Qual cor usar no botão?")
        corpo = self.painel()
        self.assertIn('href="/"><b>1</b> decisão</a>', corpo)
        self.assertIn('href="#aberto"><b>2</b> sem terminar</a>', corpo)
        self.assertIn('id="aberto" tabindex="-1"', corpo)
        self.assertIn(">Não terminou</h2>", corpo)
        self.assertNotIn("Qual cor usar", corpo)
        self.assertLess(corpo.index('href="#aberto"'), corpo.index('id="pronto"'))
        self.perguntar("E a fonte?")
        self.assertIn('href="/"><b>2</b> decisões</a>', self.abrir()[2])

    def test_sem_parada_diz_o_andamento_e_a_espera_pelo_nome(self):
        self.pedido()
        self.gh.depende[12] = [11]
        self.confere("Servidor que se atualiza", "Ainda não começou.", NAO_PRECISA)
        self.confere("Painel com o resultado", "Espera a tarefa “Servidor que se atualiza” terminar.", NAO_PRECISA)
        self.assertNotIn("#11", self.painel())
        self.gh.parar(11, "agent:in-progress")
        self.confere("Servidor que se atualiza", "A Fábrica está trabalhando nela agora.", NAO_PRECISA)
        self.gh.entregar(11)
        self.confere("Painel com o resultado", "Ainda não começou.", NAO_PRECISA)

    def test_numeros_do_topo_nao_partem_a_palavra_em_tela_estreita(self):
        estilo = self.abrir("/volta.css")[2]
        regra = estilo.split(".numero-pronto {")[1].split("}")[0]
        self.assertIn("min-width: min-content;", regra)
        self.assertIn("overflow-wrap: normal;", regra)

    def test_tarefa_na_fila_diz_de_qual_depende(self):
        self.pedido()
        self.gh.depende[12] = [11]
        for etiqueta in ("agent:queued", "agent:implement"):
            self.gh.parar(12, etiqueta)
            self.confere("Painel com o resultado", "Espera a tarefa “Servidor que se atualiza” terminar.", NAO_PRECISA)
        self.gh.parar(12, "agent:in-progress")
        self.confere("Painel com o resultado", "A Fábrica está trabalhando nela agora.", NAO_PRECISA)
        self.gh.parar(12)
        self.gh.pr_aberta(12, "agent:implement")
        self.confere("Painel com o resultado", "Está na vez de ser feita.", NAO_PRECISA)
        self.gh.citadas.clear()
        self.gh.parar(12, "agent:queued")
        self.gh.entregar(11)
        self.confere("Painel com o resultado", "Está na fila da Fábrica.", NAO_PRECISA)

    def test_dependencia_fechada_a_mao_continua_segurando_a_tarefa(self):
        self.pedido()
        self.gh.depende[12] = [11]
        self.gh.parar(12, "agent:queued")
        espera = "Espera a tarefa “Servidor que se atualiza” terminar."
        fechada = dict(state="closed", state_reason="completed", closed_at="2026-03-01T10:00:00Z")
        self.gh.issues[11].update(fechada)
        self.confere("Painel com o resultado", espera, NAO_PRECISA)
        self.gh.entregar_com_refs(11, "x")
        self.confere("Painel com o resultado", "Está na fila da Fábrica.", NAO_PRECISA)

    def test_motivo_conhecido_da_pr_vira_frase_e_diz_quem_precisa_agir(self):
        self.pedido()
        pedido = self.gh.pr_aberta(11, "agent:blocked")
        self.gh.estado_da_pr(pedido, "check vermelho: Testes", "chief")
        self.confere("Servidor que se atualiza", "Um teste automático falhou.", NAO_PRECISA)
        self.gh.estado_da_pr(pedido, "espera decisão", "dono")
        self.confere("Servidor que se atualiza", "Está esperando uma decisão.", PRECISA)
        self.gh.prs[pedido]["labels"] = [dict(name="needs-a-human")]
        self.gh.estado_da_pr(pedido, "liberação pendente", "chief")
        self.confere("Servidor que se atualiza", "Está esperando alguém liberar", NAO_PRECISA)

    def test_parada_que_so_o_dono_solta_pede_a_acao_dele(self):
        self.pedido()
        pedido = self.gh.pr_aberta(11, "agent:blocked")
        casos = (
            ("muda uma trava da Fábrica: falta o sim do dono", "Falta a sua aprovação."),
            ("só falta o sim do dono para adiar a prova", "Falta a sua aprovação."),
            ("Exige pessoa: sim; falta `Sim do dono`", "Falta a sua aprovação."),
            ("o registro de revisão diz Exige pessoa: dúvida", "Está esperando uma decisão."),
            ("as duas mudanças trazem regras opostas e a escolha é de produto", "Está esperando uma decisão."),
        )
        for motivo, frase in casos:
            with self.subTest(motivo):
                self.gh.estado_da_pr(pedido, motivo, "chief")
                self.confere("Servidor que se atualiza", frase, PRECISA)
        self.gh.estado_da_pr(pedido, "revisão com achados que o robô não conserta (x)", "chief")
        self.confere("Servidor que se atualiza", "A revisão achou problemas", NAO_PRECISA)
        self.gh.estado_da_pr(pedido, "falha ao atualizar o ramo", "chief")
        self.confere("Servidor que se atualiza", "Não deu para juntar com a versão principal.", NAO_PRECISA)

    def test_motivo_do_recibo_da_issue(self):
        self.pedido()
        self.gh.parar(11, "agent:blocked")
        self.gh.recibo(11, "tempo esgotado")
        self.confere("Servidor que se atualiza", "O tempo da tentativa acabou.", NAO_PRECISA)
        self.gh.parar(11, "needs-a-human")
        self.confere("Servidor que se atualiza", "O tempo da tentativa acabou.", PRECISA)
        self.gh.parar(11, "agent:blocked")
        self.gh.recibo(11, "aprovação do dono pendente")
        self.confere("Servidor que se atualiza", "Falta a sua aprovação.", PRECISA)

    def tentativa(self, pedido, causa, quem, head="b" * 40):
        marca = "<!-- fabrica:tentativa head=%s causa=%s chave=x travada=sim execucao=1:1 -->"
        corpo = (marca + "\n- Motivo: falhou de novo\n- Quem resolve: %s") % (head, causa, quem)
        self.gh.comentarios[pedido].append(dict(body=corpo, user=ROBO))

    def test_chamado_ao_dono_no_recibo_da_pr_vale_mais_que_o_estado_antigo(self):
        self.pedido()
        pedido = self.gh.pr_aberta(11, "needs-a-human")
        self.gh.estado_da_pr(pedido, "a execução falhou", "chief")
        self.tentativa(pedido, "passageira", "dono")
        self.confere("Servidor que se atualiza", "A tentativa de fazer falhou.", PRECISA)
        self.gh.prs[pedido]["labels"] = [dict(name="agent:blocked")]
        self.confere("Servidor que se atualiza", "A tentativa de fazer falhou.", NAO_PRECISA)
        self.gh.estado_da_pr(pedido, "motivo novo", "chief")
        self.tentativa(pedido, "passageira", "chief")
        self.confere("Servidor que se atualiza", "Uma falha passageira interrompeu o trabalho.", NAO_PRECISA)

    def test_recibo_de_outro_commit_nao_explica_a_parada_de_agora(self):
        self.pedido()
        pedido = self.gh.pr_aberta(11, "agent:blocked")
        self.gh.comentarios[pedido] = []
        self.tentativa(pedido, "passageira", "dono", head="c" * 40)
        self.confere("Servidor que se atualiza", SEM_MOTIVO, NAO_PRECISA)
        self.tentativa(pedido, "passageira", "chief")
        self.confere("Servidor que se atualiza", "Uma falha passageira interrompeu o trabalho.", NAO_PRECISA)

    def test_motivo_desconhecido_nunca_mostra_o_texto_cru(self):
        self.pedido()
        pedido = self.gh.pr_aberta(11, "agent:blocked")
        self.gh.estado_da_pr(pedido, "KeyError em /srv/segredo", "chief")
        self.confere("Servidor que se atualiza", SEM_MOTIVO, NAO_PRECISA)
        self.gh.estado_da_pr(pedido, "conflito", "chief", head="c" * 40)
        self.confere("Servidor que se atualiza", SEM_MOTIVO, NAO_PRECISA)
        for login in ("aaa", "zzz"):
            self.gh.estado_da_pr(pedido, "conflito", "chief")
            self.gh.comentarios[pedido][0]["user"] = dict(login=login, id=9)
            self.confere("Servidor que se atualiza", SEM_MOTIVO, NAO_PRECISA)
        self.gh.parar(12, "needs-a-human")
        self.gh.recibo(12, "conflito com a principal", autor=ESTRANHO)
        self.confere("Painel com o resultado", SEM_MOTIVO, PRECISA)
        self.assertNotIn("KeyError", self.painel())

    def test_entrega_parcial_e_divisao_pela_metade_contam(self):
        self.gh.spec(7, "Spec: painel")
        self.gh.tarefa(11, 7, 1, "Só a primeira")
        self.gh.entregar_com_refs(11, "x")
        self.gh.issues[11].update(state="open", state_reason=None)
        self.confere("Só a primeira", "Só uma parte entrou.", NAO_PRECISA)
        self.confere("Divisão do pedido", "A divisão em tarefas ainda não terminou.", NAO_PRECISA)
        self.gh.prs[1011]["body"] += "\n\nEntrega: falta só a prova"
        self.confere("Só a primeira", "ainda falta a prova num caso real.", NAO_PRECISA)


class Avisos(VoltaCase):
    def falhar(self):
        parar = threading.Event()

        def cai():
            parar.set()
            raise OSError("caiu")

        with mock.patch.object(self.volta, "conectar", cai), mock.patch("sys.stderr"):
            self.volta.girar(parar)
        return self.abrir()[2]

    def envelhecer(self, minutos):
        with open(self.volta.arquivo(), encoding="utf-8") as f:
            dados = json.load(f)
        lido = datetime.datetime.now().astimezone() - datetime.timedelta(minutes=minutos)
        with open(self.volta.arquivo(), "w", encoding="utf-8") as f:
            json.dump(dict(dados, lido_em=lido.isoformat()), f)
        return self.abrir()[2]

    def tudo_pronto(self):
        self.pedido()
        self.gh.entregar(11)
        self.gh.entregar(12)
        return self.painel()

    def test_falha_avisa_com_a_hora_e_nao_afirma_tudo_pronto(self):
        self.assertNotIn('class="alerta"', self.tudo_pronto())
        corpo = self.falhar()
        self.assertRegex(
            corpo, r'class="alerta" role="alert">Não consegui ler o GitHub\. [^%]*\d\d/\d\d às \d\d:\d\d\.</p>'
        )
        self.assertNotIn("<h1>Tudo ficou pronto.</h1>", corpo)
        self.assertIn("<h1>Na última leitura, tudo estava pronto.</h1>", corpo)
        self.assertIn("<b>2</b> entregas para testar", corpo)
        self.assertIn("<h1>Tudo ficou pronto.</h1>", self.painel())
        self.assertNotIn('class="alerta"', self.abrir()[2])

    def test_leitura_com_mais_de_quinze_minutos_e_velha(self):
        self.tudo_pronto()
        self.assertNotIn("Leitura velha", self.envelhecer(14))
        corpo = self.envelhecer(15.5)
        self.assertRegex(corpo, r"Leitura velha, de \d\d/\d\d às \d\d:\d\d\. Pode já ter mudado\.</p>")
        self.assertNotIn("<h1>Tudo ficou pronto.</h1>", corpo)

    def test_sem_nada_pendente_os_numeros_e_as_listas_dizem_zero(self):
        corpo = self.tudo_pronto()
        self.assertIn('<div class="numeros-volta"><a class="numero-pronto" href="#pronto">', corpo)
        self.assertIn('href="/"><b>0</b> decisões</a></div>', corpo)
        self.assertIn('<ul><li><div class="entrega" data-entrega="1011"><b>Servidor que se atualiza</b>', corpo)
        self.assertIn('<p class="vazia">Nada ficou sem terminar.</p>', corpo)

    def test_sem_leitura_boa_nao_conseguiu_ler(self):
        corpo = self.falhar()
        self.assertIn("<h1>Não consegui ler o GitHub.</h1>", corpo)
        self.assertNotIn("pronto.", corpo)


if __name__ == "__main__":
    unittest.main()
