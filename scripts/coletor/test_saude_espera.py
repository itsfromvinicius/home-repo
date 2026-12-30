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

    def test_falha_nao_fica_escondida_pela_espera(self):
        self.servicos["whatsapp"] = saude.Servico(AGORA, "success", True)
        self.gravar("web/diario-ultimo.txt", "data\n")
        self.gravar("web/nomes.json", "{}")
        self.cai(self.CHAVE, "vermelho", "falta o nome")
