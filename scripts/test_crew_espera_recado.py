import json
import os
import unittest

from scripts.test_crew import minutes_ago, utc_minutes_ago
from scripts.test_crew_espera import Fila


class RecadoDepoisDoRelatorio(Fila):
    def recado(self, texto, minutos=42, **campos):
        evento = dict(at=minutes_ago(minutos), kind="told", worker="t-job", message=texto, **campos)
        with open(os.path.join(self.state, "events.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(evento) + "\n")

    def com_relatorio_e_recado(self, texto, **campos):
        meta = self.add_worker(state="idle", turns=3, at=utc_minutes_ago(200))
        with open(meta["report"], "w") as f:
            f.write("pronto")
        os.utime(meta["report"], (self.agora - 60 * 60,) * 2)
        with open(os.path.join(self.state, "events.jsonl"), "w", encoding="utf-8"):
            pass
        self.recado(texto, **campos)
        return meta

    def antigo(self, meta):
        return self.crew.module("crew_espera").relatorio_antigo(meta)

    def test_so_o_agradecimento_depois_do_relatorio_nao_marca_parado(self):
        self.assertFalse(self.parado(self.com_relatorio_e_recado("Obrigado!")))

    def test_recado_que_nao_pede_nada_nao_envelhece_o_relatorio(self):
        for texto in (
            "obrigada",
            "Valeu 👍",
            "Muito obrigado pelo relatório.",
            "Ok, obrigado pelo trabalho",
            "Perfeito, valeu!",
            "Relatório recebido.",
            "Recebido, obrigado por avisar",
            "Ótimo trabalho, obrigado",
            "Thank you",
            "Thank you very much!",
            "Obrigado pela ajuda",
            "Muito obrigado pelo ótimo trabalho",
        ):
            self.assertFalse(self.antigo(self.com_relatorio_e_recado(texto)), texto)

    def test_na_duvida_o_recado_conta_como_pedido(self):
        for texto in (
            "refaça",
            "Obrigado, agora corrija a tela",
            "Valeu. Falta o teste",
            "Obrigado pela ajuda, falta o trabalho",
            "Obrigado, mas não ficou bom",
            "Obrigado?",
            "Recebido. Pode seguir",
            "Ok",
            "sim",
            "Perfeito",
            "👍",
            "Não recebido",
            "Obrigado. 修正してください",
            "",
        ):
            self.assertTrue(self.antigo(self.com_relatorio_e_recado(texto)), texto)

    def test_agradecimento_depois_do_pedido_nao_apaga_o_pedido(self):
        meta = self.com_relatorio_e_recado("refaça")
        self.recado("Obrigado!", minutos=1)
        self.assertTrue(self.parado(meta))

    def test_vale_o_ultimo_pedido_e_nao_o_que_o_relatorio_ja_respondeu(self):
        meta = self.com_relatorio_e_recado("faça", minutos=120)
        self.assertFalse(self.antigo(meta))
        self.recado("refaça")
        self.assertTrue(self.antigo(meta))

    def test_recado_sem_texto_gravado_conta_como_pedido(self):
        meta = self.com_relatorio_e_recado("Obrigado")
        evento = dict(at=minutes_ago(42), kind="told", worker="t-job")
        with open(os.path.join(self.state, "events.jsonl"), "w", encoding="utf-8") as f:
            f.write(json.dumps(evento) + "\n")
        self.assertTrue(self.antigo(meta))

    def test_revisao_somada_ou_liberada_conta_como_pedido(self):
        for campos in (dict(revisa=["Test#7"]), dict(liberada="pode revisar de novo")):
            self.assertTrue(self.antigo(self.com_relatorio_e_recado("Obrigado", **campos)), campos)


if __name__ == "__main__":
    unittest.main()
