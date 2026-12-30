from datetime import timedelta

from scripts.coletor import saude
from scripts.coletor.test_saude import AGORA, Copia


class EsperaDaExportacao(Copia):
    CHAVE = "whatsapp:bia-chat"

    def test_conversa_sem_vez_aguarda_sem_alerta_e_so_fica_verde_apos_conferencia(self):
        self.servicos["whatsapp"] = saude.Servico(AGORA, "success", True)
        self.gravar("web/diario-ultimo.txt", "data\n04:36:56 outra-chat RESULTADO ok\n")
        item = self.ver(self.CHAVE)
        self.assertEqual((item["cor"], item["problema"], item["conferindo"]), ("amarelo", False, True))
        self.assertEqual(item["ultima_rodada"], "ainda não rodou")
        self.assertIn("Aguardando", item["frase"])
        self.zap("RESULTADO ok")
        provisoria = self.ver(self.CHAVE)
        self.assertEqual((provisoria["cor"], provisoria["problema"]), ("amarelo", False))
        self.assertIn("conferência", provisoria["frase"])
        self.servicos["whatsapp"] = saude.Servico(AGORA, "success", False)
        final = self.ver(self.CHAVE)
        self.assertEqual((final["cor"], final["conferindo"]), ("verde", False))

    def test_nao_lida_ao_terminar_respeita_o_limite_de_72_horas(self):
        self.zap("RESULTADO NaoLida")
        self.exportacao("bia-chat", 1, horas=72)
        self.cai(self.CHAVE, "amarelo", "sem abrir")
        (self.lugares.persona / "entrada/whatsapp/bia-chat.zip").unlink()
        self.cai(self.CHAVE, "vermelho", "sem abrir")

    def test_silencio_usa_apenas_os_90_dias_anteriores_a_ultima_mensagem(self):
        self.servicos["whatsapp"] = saude.Servico(AGORA, "success", True)
        ultima = AGORA - timedelta(days=5)
        self.conversa("bia", [ultima, ultima - timedelta(days=90), ultima - timedelta(days=91)])
        self.cai(self.CHAVE, "amarelo", "parada há 5 dias")
        self.conversa("bia", [ultima, ultima - timedelta(days=89)])
        self.assertFalse(self.ver(self.CHAVE)["problema"])

    def test_falha_nao_fica_escondida_pela_espera(self):
        self.servicos["whatsapp"] = saude.Servico(AGORA, "success", True)
        self.gravar("web/diario-ultimo.txt", "data\n")
        self.gravar("web/nomes.json", "{}")
        self.cai(self.CHAVE, "vermelho", "falta o nome")
