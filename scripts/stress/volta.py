import datetime
import json
import os

from scripts.stress import banca

PEDIDO = "Arrumar a tela de teste"
CHEIA = 100
RECUSADA = "(?i)refused|could not connect|blocked by web inspector"
ATALHO = '.numero-pronto[href="#pronto"]'


class Volta(banca.Banca):
    defeitos = {
        "largura": ("volta.css", "\n.pedido, li { white-space: nowrap; }\n"),
        "corte": ("volta.css", "\n.pedido, li { white-space: nowrap; }\nmain { overflow: hidden; }\n"),
    }

    def entrar(self, textos, pedido=PEDIDO):
        lido = datetime.datetime.now().astimezone().isoformat()
        abertas = [dict(nome=texto, motivo=texto, precisa=True) for texto in textos]
        os.makedirs(self.crew.STATE, exist_ok=True)
        with open(os.path.join(self.crew.STATE, "volta.json"), "w", encoding="utf-8") as f:
            json.dump(dict(pedido=pedido, tudo=False, entregas=textos, abertas=abertas, lido_em=lido), f)
        self.abrir("/volta")
        self.ver("Lido do GitHub")

    def contar(self, quantas):
        self.assertEqual(self.tela.locator("#pronto li").count(), quantas)
        self.assertEqual(self.tela.locator("#aberto li").count(), quantas)
        self.assertEqual(self.tela.inner_text(ATALHO + " b"), str(quantas))

    def texto_enorme(self):
        self.passo("texto enorme na tela")
        self.entrar([banca.ENORME], banca.ENORME)
        self.contar(1)
        self.conferir_tela()

    def lista_vazia(self):
        self.passo("lista vazia")
        self.entrar([])
        self.contar(0)
        self.ver("Nada para testar ainda.")
        self.ver("Nada ficou sem terminar.")
        self.conferir_tela()

    def lista_cheia(self):
        self.passo("lista cheia")
        self.entrar([f"Entrega número {n}" for n in range(CHEIA)])
        self.contar(CHEIA)
        self.conferir_tela()

    def clique_duplo(self):
        self.passo("clique duplo no atalho")
        self.entrar(["Uma entrega"])
        self.tela.locator(ATALHO).dblclick()
        self.contar(1)
        self.assertEqual(self.envios, [], "a página só lê e enviou algo")
        self.conferir_tela()

    def rede_lenta(self):
        self.passo("abrir com rede lenta")
        self.atraso = banca.LENTA_S
        self.entrar(["Uma entrega"])
        self.contar(1)
        self.conferir_tela()

    def rede_caida(self):
        self.passo("aviso de rede caída")
        self.entrar(["Uma entrega"])
        self.tela.context.route(f"{self.casa}/volta", lambda rota: rota.abort("connectionrefused"))
        with self.assertRaisesRegex(Exception, RECUSADA, msg="recarregou sem avisar"):
            self.tela.reload()
        self.fotografar()

    def voltar_no_meio(self):
        self.passo("voltar depois do atalho")
        self.entrar(["Uma entrega"])
        self.tela.locator(ATALHO).click()
        self.tela.wait_for_url("**/volta#pronto")
        self.tela.go_back()
        self.tela.wait_for_url("**/volta")
        self.contar(1)
        self.conferir_tela()
