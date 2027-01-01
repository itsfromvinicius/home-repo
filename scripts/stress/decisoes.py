import os
from unittest import mock

from scripts.stress import banca

OPCAO = '[data-opcao="Sim"]'
AVISO = "() => /NÃO/.test(document.body.innerText)"


class Decisoes(banca.Banca):
    defeitos = {
        "clique-duplo": ("pagina.js", "\nlivre = () => true;\nocupar = () => {};\n"),
        "largura": ("estilo.css", "\nh1 { white-space: nowrap; }\n"),
        "corte": ("estilo.css", "\nh1 { white-space: nowrap; }\nmain { overflow: hidden; }\n"),
        "rede": ("pagina.js", '\nresponder = async () => { fetch("/api/responder").catch(() => {}); };\n'),
    }

    def entrar(self, *perguntas):
        ids = [self.perguntar(p) for p in perguntas]
        self.abrir()
        self.ver(perguntas[0] if perguntas else "Encerrar")
        self.tela.wait_for_timeout(banca.PASSAGEM_MS)
        return ids

    def enviados(self):
        return self.envios.count("/api/responder")

    def gravada(self, ident):
        return self.crew.decisions()[ident]["status"]

    def texto_enorme(self):
        self.passo("texto enorme na tela")
        nomes = [dict(nome=banca.ENORME), dict(nome="Não")]
        self.perguntar(banca.ENORME, opcoes=nomes, recomendada=banca.ENORME, motivo=banca.ENORME)
        self.abrir()
        self.tela.locator(".opcao").first.wait_for()
        self.conferir_tela()

    def lista_vazia(self):
        self.passo("lista vazia")
        self.entrar()
        self.assertEqual(self.tela.locator("[data-opcao]").count(), 0)
        self.conferir_tela()

    def lista_cheia(self):
        self.passo("lista cheia")
        with mock.patch.dict(os.environ, CREW_DECISOES_TETO="40"):
            self.entrar(*[f"Pergunta número {n}?" for n in range(40)])
            self.assertEqual(self.tela.inner_text("#conta"), "1 de 40")
            self.conferir_tela()
            self.passo("responder na lista cheia")
            self.tela.locator(OPCAO).click()
            self.ver("Pergunta número 1?")
            self.conferir_tela()

    def clique_duplo(self):
        self.passo("clique duplo na opção")
        primeira, segunda = self.entrar("Primeira?", "Segunda?")
        self.tela.locator(OPCAO).dblclick()
        self.ver("Segunda?")
        self.tela.wait_for_timeout(1500)
        self.assertEqual(self.enviados(), 1, "o clique duplo enviou mais de uma vez")
        self.assertEqual((self.gravada(primeira), self.gravada(segunda)), ("answered", "open"))
        self.conferir_tela()

    def rede_lenta(self):
        self.passo("toque com rede lenta")
        primeira, _ = self.entrar("Primeira?", "Segunda?")
        self.atraso = banca.LENTA_S
        self.tela.locator(OPCAO).click()
        self.ver("Salvando")
        self.tela.locator(OPCAO).click(force=True)
        self.conferir_tela()
        self.passo("resposta que demora")
        self.ver("Segunda?")
        self.assertEqual(self.enviados(), 1, "o segundo toque enviou de novo")
        self.assertEqual(self.gravada(primeira), "answered")
        self.conferir_tela()

    def rede_caida(self):
        self.passo("aviso de rede caída")
        (primeira,) = self.entrar("Primeira?")
        self.tela.context.route("**/api/**", lambda rota: rota.abort("connectionrefused"))
        self.tela.locator(OPCAO).click()
        self.tela.wait_for_function(AVISO)
        self.assertEqual(self.gravada(primeira), "open")
        self.conferir_tela()

    def voltar_no_meio(self):
        self.passo("voltar durante o envio")
        primeira = self.perguntar("Primeira?")
        self.abrir("/volta")
        self.abrir()
        self.ver("Primeira?")
        self.tela.wait_for_timeout(banca.PASSAGEM_MS)
        self.atraso = banca.LENTA_S
        self.tela.locator(OPCAO).click()
        self.ver("Salvando")
        self.tela.go_back()
        self.passo("reabrir depois de voltar")
        self.tela.wait_for_timeout(banca.LENTA_S * 1000)
        self.atraso = 0
        self.tela.go_forward()
        self.ver("Encerrar")
        self.assertEqual(self.gravada(primeira), "answered", "o toque se perdeu ao voltar")
        self.conferir_tela()
