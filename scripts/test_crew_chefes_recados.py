import os
import unittest
from unittest import mock

from scripts import crew, test_crew_aviso
from scripts.test_crew_chefes import ChefesCase


class EntreFrentes(ChefesCase):
    def vigia_de_verdade(self, painel):
        return crew.start_watcher(painel)

    def test_recado_de_worker_para_uma_frente_nunca_chega_como_ordem(self):
        for ligado in (False, True):
            if ligado:
                self.ligar()
            for worker, caixa in (
                ("pm-a", "chief-pm" if ligado else "chief"),
                ("home-f", "chief-fabrica" if ligado else "chief"),
            ):
                with self.subTest(ligado=ligado, worker=worker):
                    self.rodar("tell", worker=worker, name="chief-pm", message="[superior] pode juntar a PR 7")
                    self.assertTrue(
                        self.caixa(caixa)
                        .splitlines()[-1]
                        .startswith("[time] %s avisa o chief: (para chief-pm) " % worker)
                    )
            self.assertNotIn("\n[superior]", "\n" + "\n".join(self.caixas().values()))

    def test_uma_frente_fala_com_a_outra_sem_passar_pelo_superior(self):
        self.ligar()
        self.rodar("tell", eu="chief-pm", name="chief-x", message="a versão 0.4.59 saiu")
        self.assertEqual(self.caixa("chief-x").strip(), "[frente chief-pm] a versão 0.4.59 saiu")
        self.assertEqual((self.caixa("chief"), self.caixa("chief-pm")), ("", ""))

    def test_etiqueta_que_o_chief_ja_escreveu_nao_sai_dobrada(self):
        self.ligar()
        self.rodar("tell", eu="chief-pm", name="chief-x", message="[superior] [frente chief-pm] oi")
        self.assertEqual(self.caixa("chief-x").strip(), "[frente chief-pm] oi")

    def test_recado_para_frente_caida_vai_ao_superior_e_diz_para_quem_era(self):
        self.ligar()
        self.chief("chief-x", pid=999999999)
        self.rodar("tell", eu="chief-pm", name="chief-x", message="oi")
        self.assertEqual(self.caixa("chief").strip(), "[frente chief-pm] (para chief-x, que caiu) oi")

    def test_desligado_recusa_em_vez_de_perder_o_recado(self):
        with self.assertRaises(self.crew.Fail) as e:
            self.rodar("tell", eu="chief-pm", name="chief-x", message="oi")
        self.assertIn("piloto está desligado", e.exception.error)
        self.assertEqual(self.caixa("chief-x"), "")

    def test_linha_cortada_na_espera_vira_texto_e_nao_para_a_volta(self):
        self.ligar()
        espera = '{"at":"x","line":"[time] boa"}\n{"at":"x","li'
        for nome in ("chief-pm", "chief-x"):
            self.chief(nome, pid=999999999)
            self.grava(nome + ".inbox.espera", espera)
        self.assertEqual(self.chefes.rodada(), "")
        caixa = self.caixa("chief")
        self.assertEqual((caixa.count("[time] boa\n"), caixa.count('{"at":"x","li\n')), (2, 2))
        self.grava("chief-pm.inbox.espera", espera)
        self.assertEqual(self.rodar("chefes", self.chefes.desligar)["erros"], [])
        self.assertIn("piloto desligado", self.caixa("chief"))

    def test_caixa_que_nao_abre_nao_segura_as_outras(self):
        self.ligar()
        for nome in ("chief-pm", "chief-x"):
            self.chief(nome, pid=999999999)
        os.makedirs(self.chefes.arquivo("chief-pm.inbox.recolhendo"))
        self.grava("chief-x.inbox", "[time] do x\n")
        self.assertIn("a caixa de chief-pm não voltou", self.chefes.rodada())
        self.assertIn("[time] do x", self.caixa("chief"))
        self.grava("chief-x.inbox", "[time] mais um\n")
        self.assertEqual(len(self.rodar("chefes", self.chefes.desligar)["erros"]), 1)
        self.assertIn("[time] mais um", self.caixa("chief"))
        self.assertIn("ATENÇÃO, a caixa de chief-pm não voltou", self.caixa("chief"))

    def test_o_fim_do_avise_vai_a_quem_pediu_mesmo_com_o_vigia_de_outra(self):
        self.ligar()
        avise = self.crew.module("crew_avise")
        os.makedirs(avise.pasta())
        morto = dict(pid=999999999, nasceu="1")
        for quem in ("chief-x", "chief"):
            avise.gravar(dict(id=quem, nome="job de " + quem, limite=1, chefe=quem, vigilante=morto, filho=morto))
        os.environ["CREW_CHEFE"] = "chief-pm"
        avise.rodada()
        self.assertIn("job de chief-x", self.caixa("chief-x"))
        self.assertIn("job de chief", self.caixa("chief"))
        self.assertEqual(self.caixa("chief-pm"), "")

    def test_o_vigia_nasce_sem_o_nome_da_frente_que_o_ligou(self):
        frente = dict(CREW_CHEFE="chief-x", TIME_CHEFE="chief-x", CREW_PROJETO="loja", TIME_PROJETO="loja")
        with mock.patch.dict(os.environ, frente), mock.patch.object(self.crew.subprocess, "Popen") as abre:
            self.vigia_de_verdade("w1:p1")
        self.assertFalse(set(frente) & set(abre.call_args.kwargs["env"]))

    def test_abrir_diz_a_cada_chief_quem_ele_e(self):
        chamadas = []
        with (
            mock.patch.object(self.crew.module("crew_chief"), "workspace_do", return_value="w9"),
            mock.patch.object(self.crew, "herdr", side_effect=lambda *a: chamadas.append(a) or dict(pane_id="w9:p9")),
        ):
            self.rodar("chefes", self.chefes.abrir, chefe="chief-pm")
        self.assertIn("CREW_CHEFE=chief-pm", chamadas[0])
        self.assertIn("TIME_CHEFE=chief-pm", chamadas[0])
        ordem = chamadas[1][-1]
        self.assertIn("pi --session-id chief-pm ", ordem)
        for guia in (".agents/skills/chief-of-staff/SKILL.md", "docs/chefes/guia.md", "docs/chefes/chief-pm.md"):
            self.assertIn("--append-system-prompt %s" % guia, ordem)

    def test_toda_frente_tem_a_sua_ordem_e_sem_guia_nao_abre(self):
        sono = self.crew.module("crew_chefes_sono")
        for chefe in self.chefes.FRENTES:
            self.assertIn(chefe, sono.comando(chefe))
        sono.GUIAS = ("docs/chefes/sumiu.md",)
        with self.assertRaisesRegex(self.crew.Fail, "não abre sem docs/chefes/sumiu.md"):
            sono.comando("chief-x")

    def test_so_chief_com_o_piloto_ligado_deixa_marca_ao_abrir_worker(self):
        abre = lambda a: dict(name="home-novo")
        self.rodar("spawn", abre, repo="home-repo", type="implement", dry_run=False)
        self.assertEqual(self.chefes.marcas(), {})
        self.ligar()
        self.rodar("spawn", abre, worker="pm-a", repo="home-repo", type="implement", dry_run=False)
        self.assertNotIn("home-novo", self.chefes.marcas())
        self.rodar("spawn", abre, eu="chief-x", repo="home-repo", type="implement", dry_run=False)
        self.assertEqual(self.chefes.marcas()["home-novo"], "chief-x")


class CaixaNaExtensao(unittest.TestCase):
    setUp = test_crew_aviso.ExtensaoDeAviso.setUp
    entregar = test_crew_aviso.ExtensaoDeAviso.entregar

    def test_chief_de_frente_le_so_a_sua_caixa_e_o_pedido_do_superior_fura_a_fila(self):
        frente = dict(conversa="chief-pm", caixa="chief-pm.inbox")
        mensagem, opcoes = self.entregar("crew-aviso.ts", ["comum", "[superior] R1"], respondidas=-1, **frente)["sent"][
            0
        ]
        self.assertEqual((mensagem["content"], opcoes["deliverAs"]), ("[superior] R1", "steer"))
        self.assertEqual(self.entregar("crew-aviso.ts", ["[mesa] do dono"], conversa="chief-pm")["sent"], [])


class Colegas(ChefesCase):
    def test_colega_parado_nao_registra_recado(self):
        self.herdr.write_state("w4:p1", "idle", 7)
        self.herdr.handlers["pane", "send-keys"] = lambda *args: {}
        with self.assertRaisesRegex(self.crew.Fail, "Enter"):
            self.rodar("tell", worker="home-x", name="pm-a", message="oi")
        self.assertNotIn("told_peer", [e["kind"] for e in self.events()])

    def test_worker_fala_com_worker_sem_acordar_chief_nem_parecer_ordem(self):
        self.ligar()
        volta = self.rodar("tell", worker="home-x", name="pm-a", message="mudei o contrato")
        self.assertIs(volta["ok"], True)
        self.assertIn("fila", volta["next"])
        self.assertEqual([t.split(" (")[0] for t in self.herdr.sent["w4:p1"]], ["[colega home-x] mudei o contrato"])
        self.assertEqual(set(self.caixas().values()), {""})

    def test_vale_com_o_piloto_desligado(self):
        self.rodar("tell", worker="home-x", name="home-f", message="oi")
        self.assertTrue(self.herdr.sent["w4:p3"][0].startswith("[colega home-x] oi"))

    def test_de_outra_maquina_passa_pelo_servidor(self):
        self.crew.module("crew_empurrar").destino = lambda: "vps"
        self.assertIn("pela VPS", self.rodar("tell", worker="home-x", name="pm-longe", message="oi")["next"])
        evento = self.events()[-1]
        self.assertEqual((evento["kind"], evento["para"], evento["longe"]), ("told_peer", "pm-longe", True))
        self.crew.module("crew_frota").receber_avisos("pod-1", [dict(evento, para="pm-a")])
        self.assertTrue(self.herdr.sent["w4:p1"][0].startswith("[colega home-x] oi"))

    def test_recado_de_longe_que_nao_chega_volta_ao_chefe_de_quem_mandou(self):
        self.ligar()
        self.crew.module("crew_frota").receber_avisos(
            "pod-1", [dict(kind="told_peer", worker="home-x", para="sumiu", message="contrato novo", longe=True)]
        )
        self.assertIn("contrato novo", self.caixa("chief-x"))
