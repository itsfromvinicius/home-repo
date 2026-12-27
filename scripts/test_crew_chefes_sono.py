import json
import os
from unittest import mock

from scripts.test_crew import CHIEF
from scripts.test_crew_chefes import ChefesCase


class Sono(ChefesCase):
    def setUp(self):
        super().setUp()
        self.ligar()
        self.sono = self.crew.module("crew_chefes_sono")
        self.sono.FECHANDO_SEGUNDOS = 0
        self.abertos, self.fechados = [], []
        self.crew.herdr = self.herdr_de_mentira
        self.trocar(self.crew.module("crew_chief"), "workspace_do", lambda _painel: "w9")
        self.trocar(self.crew.module("crew_chief"), "fechar", self.fechar)
        self.falha = None

    def trocar(self, onde, nome, valor):
        troca = mock.patch.object(onde, nome, valor)
        troca.start()
        self.addCleanup(troca.stop)

    def herdr_de_mentira(self, *a):
        if self.falha:
            raise self.crew.Fail("herdr", self.falha)
        if "run" in a:
            self.abertos.append(a[-1].split()[2])
        return dict(pane_id="w9:p9")

    def fechar(self, painel):
        self.fechados.append(painel)
        for chefe in self.chefes.FRENTES:
            if self.crew.file_state(self.chefes.arquivo(chefe + ".json")).get("pane") == painel:
                self.grava(chefe + ".json", json.dumps(dict(state="gone", pid=os.getpid())))

    def parar(self, chefe, estado="idle", minutos=21):
        antes = self.crew.datetime.datetime.now(self.crew.datetime.timezone.utc) - self.crew.datetime.timedelta(minutes=minutos)
        self.grava(chefe + ".json", json.dumps(dict(state=estado, pid=os.getpid(), pane="p-" + chefe, at=antes.isoformat())))

    def dormindo(self, chefe="chief-pm"):
        self.parar(chefe)
        self.chefes.rodada()
        self.assertTrue(self.sono.dorme(chefe))

    def test_so_dorme_quem_esta_parada_ha_tempo_e_sem_recado(self):
        for nome, prepara in {"trabalhando": lambda: self.parar("chief-pm", "working"), "parou agora": lambda: self.parar("chief-pm", minutos=5),
                              "com recado": lambda: (self.parar("chief-pm"), self.grava("chief-pm.inbox", "[time] x\n"))}.items():
            with self.subTest(nome):
                prepara()
                self.chefes.rodada()
                self.assertEqual(self.fechados, [])
        self.grava("chief-pm.inbox", "")
        self.grava("chief-pm.inbox.espera", json.dumps(dict(at="x", line="[time] rotina")) + "\n")
        self.chefes.rodada()
        self.chefes.rodada()
        self.assertEqual((self.fechados, self.abertos), (["p-chief-pm"], []))
        self.assertNotIn("caiu", self.caixa("chief"))
        self.assertIn("rotina", self.crew.file_text(self.chefes.arquivo("chief-pm.inbox.espera")))

    def test_pedido_do_dono_aviso_e_recado_acordam_uma_vez_e_ficam_na_caixa_dela(self):
        self.dono_escreve()
        jeitos = {"pedido": lambda: self.repassar(), "recado": lambda: self.rodar("tell", eu="chief-x", name="chief-pm", message="oi"),
                  "aviso": lambda: self.crew.module("crew_vigia").avisar(CHIEF, [dict(kind="gone", worker="pm-a", texto="caiu")])}
        for nome, chega in jeitos.items():
            with self.subTest(nome):
                self.abertos.clear()
                self.grava("chief-pm.inbox", "")
                self.dormindo()
                chega()
                self.chefes.rodada()
                self.chefes.rodada()
                self.assertEqual(self.abertos, ["chief-pm"])
                self.assertNotEqual(self.caixa("chief-pm"), "")
                self.assertEqual(self.caixa("chief"), "")
                self.chief("chief-pm")
                self.chefes.rodada()
                self.assertFalse(self.sono.dorme("chief-pm"))

    def test_quem_nao_abre_vira_queda_e_nada_se_perde(self):
        self.dono_escreve()
        self.dormindo()
        self.falha = "sem memória"
        self.repassar()
        self.assertEqual(self.caixa("chief"), "")
        self.crew.minutes_since = lambda _at: 4
        self.chefes.rodada()
        self.chefes.rodada()
        self.assertIn("chief-pm caiu", self.caixa("chief"))
        self.assertIn("posta no X", self.caixa("chief"))

    def test_painel_que_nao_fecha_nao_conta_como_dormindo(self):
        self.parar("chief-pm")
        self.trocar(self.crew.module("crew_chief"), "fechar", lambda _painel: None)
        self.assertIn("não fechou para dormir", self.chefes.rodada())
        self.assertFalse(self.sono.dorme("chief-pm"))
        self.assertTrue(self.chefes.de_pe("chief-pm"))

    def test_abre_uma_por_vez_e_so_com_memoria(self):
        for chefe in ("chief-pm", "chief-x"):
            self.dormindo(chefe)
        self.crew.module("crew_pesado").memoria_livre_gib = lambda: 0.9
        self.grava("chief-pm.inbox", "[time] a\n")
        self.grava("chief-x.inbox", "[time] b\n")
        self.assertIn("espera memória", self.chefes.rodada())
        self.assertEqual((self.abertos, self.caixa("chief")), ([], ""))
        self.crew.module("crew_pesado").memoria_livre_gib = lambda: 1
        self.assertIn("acabar de abrir", self.chefes.rodada())
        self.assertEqual(len(self.abertos), 1)
        self.chief(self.abertos[0])
        self.chefes.rodada()
        self.chefes.rodada()
        self.assertEqual(sorted(self.abertos), ["chief-pm", "chief-x"])

    def test_desligado_ninguem_dorme_nem_acorda(self):
        self.dormindo()
        self.rodar("chefes", self.chefes.desligar)
        self.parar("chief-x")
        self.fechados.clear()
        self.grava("chief-pm.inbox", "[time] x\n")
        self.assertEqual(self.chefes.rodada(), "")
        self.assertEqual((self.abertos, self.fechados, self.sono.dorme("chief-pm")), ([], [], False))
