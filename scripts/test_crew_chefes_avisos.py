import os

from scripts.test_crew import CHIEF
from scripts.test_crew_chefes import ChefesCase


class TabelaDeAvisos(ChefesCase):
    def setUp(self):
        super().setUp()
        self.ligar()
        self.chief("chief-coletor")

    def so_em(self, caixa, texto):
        self.assertEqual({nome: lida.count(texto) for nome, lida in self.caixas().items() if texto in lida}, {caixa: 1})

    def avisar(self, **aviso):
        self.crew.module("crew_vigia").avisar(CHIEF, [aviso])

    def test_worker_parado_vai_a_frente_dele(self):
        self.avisar(kind="stopped", worker="pm-a", texto="pm-a: parou")
        self.so_em("chief-pm", "pm-a: parou")

    def test_pergunta_de_worker_vai_a_frente_dele(self):
        self.add_events([dict(kind="question_for_chief", worker="home-x", id="P1", question="qual cor?")])
        self.rodada()
        self.so_em("chief-x", "qual cor?")

    def test_pergunta_ao_dono_sem_resposta_ha_24_h_vai_a_frente_de_quem_perguntou(self):
        self.crew.log_decision(dict(id="D7", at="2026-12-20T10:00:00Z", worker="pm-a", repo="PerpetualMiner", question="qual preço?", status="open", para="dono"))
        self.crew.module("crew_prazos").rodada(CHIEF)
        self.so_em("chief-pm", "qual preço?")

    def test_pr_pronta_e_pr_orfa_vao_a_fabrica_mesmo_de_worker_de_outra_frente(self):
        for tipo in ("pr_ready_review", "pr_orfa", "revisao_auto"):
            with self.subTest(tipo):
                self.avisar(kind=tipo, worker="pm-a", repo="PerpetualMiner", number=7, texto=tipo + " aqui")
                self.so_em("chief-fabrica", tipo + " aqui")

    def test_pr_pronta_para_merge_chega_tambem_a_frente_dona_que_a_poe_na_fila(self):
        self.avisar(kind="pr_ready_merge", worker="pm-a", repo="PerpetualMiner", number=7, texto="loja#7 pronta")
        self.assertEqual({nome: lida.count("loja#7 pronta") for nome, lida in self.caixas().items() if lida}, {"chief-pm": 1, "chief-fabrica": 1})

    def test_pr_pronta_para_merge_da_propria_fabrica_chega_uma_vez(self):
        self.avisar(kind="pr_ready_merge", worker="home-f", repo="home-repo", number=8, texto="home#8 pronta")
        self.so_em("chief-fabrica", "home#8 pronta")

    def test_fim_do_merge_vai_a_frente_que_pediu_e_sem_frente_vai_a_fabrica(self):
        for pediu, caixa in (("chief-pm", "chief-pm"), ("chief", "chief-fabrica"), (None, "chief-fabrica")):
            with self.subTest(pediu):
                self.assertEqual(self.chefes.caixa_de_quem_pediu(pediu), caixa)

    def test_calado_fica_so_no_arquivo_e_pr_pronta_ainda_chega_a_frente(self):
        self.avisar(kind="merged", worker="pm-a", repo="PerpetualMiner", number=7, texto="loja#7 mesclada")
        self.avisar(kind="pr_ready_merge", worker="pm-a", repo="PerpetualMiner", number=8, texto="loja#8 pronta")
        with open(os.path.join(self.crew.STATE, "resumo.md"), encoding="utf-8") as f:
            resumo = f.read()
        self.assertIn("loja#7 mesclada", resumo)
        self.assertIn("loja#8 pronta", resumo)
        self.assertEqual([c for c in ("chief", *self.chefes.FRENTES) if "loja#7" in self.caixa(c)], [])
        self.assertEqual([c for c in ("chief", *self.chefes.FRENTES) if "loja#8" in self.caixa(c)], ["chief-fabrica", "chief-pm"])

    def test_avise_que_deu_certo_volta_a_frente_que_pediu(self):
        avise = self.crew.module("crew_avise")
        os.makedirs(avise.pasta(), exist_ok=True)
        avise.encerrar(dict(id="a1", nome="prova", de_outro=True, chefe="chief-pm"), avise.DEU_CERTO)
        self.so_em("chief-pm", "prova")
        avise.encerrar(dict(id="a2", nome="carga", de_outro=True, chefe="chief"), avise.DEU_CERTO)
        self.assertNotIn("carga", self.caixa("chief"))
        self.derrubar("chief-pm")
        avise.encerrar(dict(id="a3", nome="tardio", de_outro=True, chefe="chief-pm"), avise.DEU_CERTO)
        self.assertNotIn("tardio", self.caixa("chief"))
        avise.encerrar(dict(id="a4", nome="quebrou", de_outro=True, chefe="chief-pm"), "acabou com erro")
        self.so_em("chief", "quebrou")

    def test_rotina_vai_a_fabrica(self):
        self.rodar("tell", name="chief", message="backup terminou")
        self.so_em("chief-fabrica", "backup terminou")

    def test_posts_vao_ao_x(self):
        for texto in ("x-posts: o dono RECUSOU pc", "x-posts: saiu", "relógio dos posts: atrasado"):
            with self.subTest(texto):
                self.rodar("tell", name="chief", message=texto)
                self.so_em("chief-x", texto)

    def test_whatsapp_e_coletores_vao_ao_coletor(self):
        for texto in ("[whatsapp diario] falhou", "[coletor painel] amarelo", "[voz diária] rodou"):
            with self.subTest(texto):
                self.rodar("tell", name="chief", message=texto)
                self.so_em("chief-coletor", texto)

    def test_aviso_de_worker_com_inicio_de_servico_continua_na_frente_dele(self):
        self.rodar("tell", worker="pm-a", name="chief", message="x-posts: oi")
        self.so_em("chief-pm", "x-posts: oi")

    def test_pronta_para_revisao_vai_a_fabrica_mesmo_dita_por_worker_de_outra_frente(self):
        self.crew.module("crew_conversa").notice("pm-a", self.chefes.PRONTA_PARA_REVISAO + " loja#7")
        self.so_em("chief-fabrica", "loja#7")

    def test_aviso_que_vem_de_outra_maquina_segue_a_mesma_tabela(self):
        for quem, texto, caixa in (("chief", "x-posts: saiu", "chief-x"), ("chief", "[whatsapp diario] falhou", "chief-coletor"), ("chief", "backup terminou", "chief-fabrica"),
                                   ("pm-a", "travei", "chief-pm"), ("pm-a", self.chefes.PRONTA_PARA_REVISAO + " loja#8", "chief-fabrica")):
            with self.subTest(texto):
                self.crew.module("crew_frota").receber_avisos("pc", [dict(kind="told_chief", worker=quem, message=texto)])
                self.so_em(caixa, texto)

    def derrubar(self, *frentes):
        for frente in frentes:
            self.crew.module("crew_chefes_sono").tirar_a_marca(frente)
            self.chief(frente, pid=999999999)

    def test_pr_pronta_sobe_uma_vez_quando_a_fabrica_cai(self):
        self.derrubar("chief-fabrica")
        self.avisar(kind="pr_ready_review", worker="pm-a", texto="revisar loja#5")
        self.so_em("chief", "revisar loja#5")
        self.avisar(kind="pr_ready_merge", worker="pm-a", texto="juntar loja#5")
        self.assertEqual([self.caixa(c).count("juntar loja#5") for c in ("chief", "chief-pm")], [1, 1])
        self.derrubar("chief-pm")
        self.avisar(kind="pr_ready_merge", worker="pm-a", texto="juntar loja#6")
        self.so_em("chief", "juntar loja#6")
        self.avisar(kind="merged", worker="pm-a", texto="juntada loja#6")
        self.assertNotIn("juntada loja#6", self.caixa("chief"))

    def test_com_a_frente_caida_vai_uma_vez_ao_geral(self):
        self.derrubar("chief-coletor", "chief-pm")
        self.rodar("tell", name="chief", message="[whatsapp diario] falhou")
        self.avisar(kind="stopped", worker="pm-a", texto="pm-a: parou")
        self.so_em("chief", "[whatsapp diario] falhou")
        self.so_em("chief", "pm-a: parou")

    def test_com_o_piloto_desligado_tudo_continua_no_geral(self):
        self.rodar("chefes", self.chefes.desligar)
        self.rodar("tell", name="chief", message="x-posts: saiu")
        self.avisar(kind="stopped", worker="pm-a", texto="pm-a: parou")
        self.avisar(kind="pr_ready_merge", worker="pm-a", texto="loja#9 pronta")
        self.so_em("chief", "x-posts: saiu")
        self.so_em("chief", "pm-a: parou")
        self.assertFalse([c for c in ("chief", *self.chefes.FRENTES) if "loja#9" in self.caixa(c)])
        with open(os.path.join(self.crew.STATE, "resumo.md"), encoding="utf-8") as resumo:
            self.assertIn("loja#9 pronta", resumo.read())
