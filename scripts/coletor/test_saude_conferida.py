import json
from datetime import timedelta

from scripts.coletor import saude, saude_pagina
from scripts.coletor.test_saude import AGORA, Copia

CHAVE = "whatsapp:bia-chat"
FIM = AGORA - timedelta(hours=5)


class Conferido(Copia):
    def faixa(self):
        return saude_pagina._faixa(saude.montar(self.lugares, self.servicos, AGORA), "")

    def test_so_o_conferidor_decide_o_que_e_limite(self):
        for resultado, grupo, frase in (
            ("Temporarias", "temporarias", "mensagens temporárias"),
            ("Parcial", "so parte veio", "só parte veio"),
            ("Buraco", "nao alcanca o guardado", "histórico sem continuidade"),
            ("Curta", "historico que o celular nao mandou", "histórico não carregado"),
        ):
            self.zap("RESULTADO " + resultado)
            self.conferir(grupo)
            item = self.ver(CHAVE)
            self.assertEqual((item["cor"], item["problema"]), ("neutro", False))
            self.assertEqual(item["frase"], f"Limite conhecido: {frase}. Guardada até 10/03/2026.")
            self.assertEqual(
                self.faixa(),
                {"cor": "neutro", "texto": "WhatsApp: há limites conhecidos."},
            )
            self.conferir("acao")
            self.assertEqual(self.ver(CHAVE)["cor"], "vermelho")
            self.assertEqual(self.faixa()["cor"], "vermelho")

    def test_sem_registros_nao_inventa_data(self):
        self.zap("RESULTADO Temporarias")
        self.gravar("persona/bruto/whatsapp.jsonl", "")
        self.conferir("temporarias")
        item = self.ver(CHAVE)
        self.assertEqual(item["cor"], "neutro")
        self.assertIn("Nada guardado", item["frase"])

    def test_sem_novidade_so_quando_confirmado(self):
        self.zap("RESULTADO SemNovidade")
        (self.lugares.web / "confere.json").unlink()
        self.assertEqual(self.ver(CHAVE)["cor"], "vermelho")
        self.conferir("aceita", em=FIM)
        self.assertEqual(self.ver(CHAVE)["cor"], "verde")
        self.assertEqual(self.faixa()["cor"], "verde")
        self.conferir("acao")
        self.assertEqual(self.ver(CHAVE)["cor"], "vermelho")

    def test_sem_prova_da_mesma_rodada_nao_suaviza_nem_ok(self):
        for texto in ("{", "null", '{"problemas": []}'):
            self.gravar("web/confere.json", texto)
            self.assertEqual(self.ver(CHAVE)["cor"], "vermelho")
        for decisao in (None, {}, "", "outro"):
            self.conferir(decisao)
            self.assertEqual(self.ver(CHAVE)["cor"], "vermelho")
        segundo = timedelta(seconds=1)
        for fim, em in (
            (FIM - segundo, AGORA),
            (FIM + segundo, AGORA),
            (FIM, FIM - segundo),
            (FIM, AGORA + segundo),
        ):
            self.conferir("aceita", fim, em)
            self.assertEqual(self.ver(CHAVE)["cor"], "vermelho")

    def test_tentativa_com_mesma_hora_mas_outro_diario(self):
        self.zap("RESULTADO Parcial")
        self.conferir("so parte veio")
        self.gravar(
            "web/diario-ultimo.txt",
            "nova tentativa\n01:02:03 bia-chat RESULTADO Parcial\nsaida 1\n",
        )
        self.assertEqual(self.ver(CHAVE)["cor"], "vermelho")

    def test_resumo_do_diario_precisa_ser_identico(self):
        arquivo = self.lugares.web / "confere.json"
        parecer = json.loads(arquivo.read_text())
        for outro in ("0" * 64, "f" * 64):
            self.gravar("web/confere.json", json.dumps({**parecer, "diario": outro}))
            self.assertEqual(self.ver(CHAVE)["cor"], "vermelho")

    def test_acoes_primeiro_depois_limites_antes_de_sucessos(self):
        base = self.ver(CHAVE)
        cores = ["vermelho", "amarelo", "neutro", "verde"]
        itens = [{**base, "cor": cor} for cor in reversed(cores)]
        html = saude_pagina._lista(itens)
        posicoes = [html.index(f'<li class="{cor}">') for cor in cores]
        self.assertEqual(posicoes, sorted(posicoes))

    def test_conferencia_vale_ate_a_rodada_diaria_seguinte(self):
        for decisao, resultado, boa in (("so parte veio", "Parcial", "neutro"), ("aceita", "ok", "verde")):
            for horas, cor in ((21, boa), (24, boa), (26, boa), (27, "vermelho")):
                with self.subTest(decisao=decisao, horas=horas):
                    fim = AGORA - timedelta(hours=horas)
                    self.zap("RESULTADO " + resultado, fim)
                    self.exportacao("bia-chat", 10, horas=horas)
                    self.conferir(decisao, fim, fim)
                    self.assertEqual(self.ver(CHAVE)["cor"], cor)
        self.cai(CHAVE, "vermelho", "não é exportado há mais de um dia")

    def test_acao_e_falhas_independentes_prevalecem(self):
        for motivo, frase in (
            ("pendencia", "aviso"),
            ("queda", "contagem caiu"),
            ("mudanca", "motivo mudou"),
            ("parada", "parou de avançar"),
            ("acao", "conferidor"),
        ):
            self.conferir(motivo)
            self.cai(CHAVE, "vermelho", frase)
        self.zap("RESULTADO Parcial")
        self.conferir("so parte veio")
        self.servicos["whatsapp"] = saude.Servico(AGORA, "success", True)
        self.assertIn("em andamento", self.faixa()["texto"])
        self.servicos["whatsapp"] = saude.Servico(None, "success", False)
        self.cai(CHAVE, "vermelho", "desligada")
