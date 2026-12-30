import unittest
from datetime import timedelta

from scripts.posts_x import marcar, revisar
from scripts.posts_x.test_tela_pagina import Tela


class HorarioSugerido(Tela):
    def sugerir(self, numero, **depois):
        quando = marcar.agora_no_fuso(self.pasta) + timedelta(**depois)
        sugerida = {"dia": f"{quando:%Y-%m-%d}", "hora": f"{quando:%H:%M}"}
        self.por(numero, sugerida)
        return sugerida

    def por(self, numero, sugerida):
        dados = revisar.ler(self.pasta)
        next(p for p in dados["posts"] if p["id"] == numero)["sugestao"] = sugerida
        revisar.gravar(self.pasta, dados)

    def botao(self, numero="a"):
        self.abrir()
        grande = self.pagina.locator(f'button.principal[data-a="marcar"][data-id="{numero}"]').first
        return {"dia": grande.get_attribute("data-dia"), "hora": grande.get_attribute("data-hora")}

    def test_oferece_o_sugerido_e_marca_nele_com_um_toque(self):
        self.lembrar("api")
        sugerida = self.sugerir("a", hours=2)
        self.assertEqual(self.botao(), sugerida)
        self.cabe("sugerido")
        self.tocar("marcar", '[data-id="a"].principal')
        self.aviso(sugerida["hora"])
        agenda = marcar.agenda_de(marcar.fila.ler(self.pasta), "a")
        self.assertEqual((agenda["dia"], agenda["hora"]), (sugerida["dia"], sugerida["hora"]))

    def test_sem_sugestao_passada_ou_quebrada_cai_no_padrao(self):
        self.sugerir("a", hours=-2)
        self.assertEqual(self.botao()["hora"], marcar.SUGESTAO)
        for quebrada in (None, {}, {"dia": "2099-01-01"}, {"dia": "amanhã", "hora": "14:00"}):
            self.por("a", quebrada)
            self.assertEqual(self.botao()["hora"], marcar.SUGESTAO, quebrada)

    def test_sugestao_ocupada_por_outro_marcado_nao_e_oferecida(self):
        sugerida = self.sugerir("a", days=2)
        self.pedir("agendar", id="b", caminho="api", **sugerida)
        self.assertEqual(self.botao()["hora"], marcar.SUGESTAO)


if __name__ == "__main__":
    unittest.main()
