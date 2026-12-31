import json
import os
from unittest import mock

from scripts.test_crew import CHIEF
from scripts.test_crew_fila import SEM_MEMORIA, FilaCase

FRENTES_VIVAS = ("chief", "chief-atencao", "chief-x", "chief-pm", "chief-fabrica", "chief-coletor")


class GerenteCase(FilaCase):
    def setUp(self):
        super().setUp()
        self.chefes = self.crew.module("crew_chefes")
        self.gerente = self.crew.module("crew_gerente")
        for nome in FRENTES_VIVAS:
            self.grava(nome + ".json", json.dumps(dict(state="idle", pid=os.getpid(), turns=1)))
            self.grava(nome + ".inbox", "")
        self.grava("chefes.json", json.dumps(dict(desde="2026-12-26T00:00:00+01:00")))
        self.sem_folga()
        self.inicio = self.crew.time.time()

    def sem_folga(self):
        self.recursos(folga=False, motivo=SEM_MEMORIA)

    def grava(self, nome, texto):
        os.makedirs(os.path.join(self.state, "_chief"), exist_ok=True)
        self.crew.write_text(os.path.join(self.state, "_chief", nome), texto)

    def caixa(self, nome):
        return self.crew.file_text(os.path.join(self.state, "_chief", nome + ".inbox"))

    def com_a_frente(self, task, chefe, **extra):
        return self.spawn(task, chefe=chefe, **extra)

    def daqui_a(self, minutos):
        return mock.patch.object(self.crew.time, "time", return_value=self.inicio + minutos * 60)


class SoRegistro(GerenteCase):
    def test_mesclada_e_espera_na_fila_nao_acordam_ninguem(self):
        self.add_events(
            [
                dict(kind="merged", worker="home-a"),
                dict(kind="fila_espera", worker="home-b", motivo="memória", minutos=70),
            ]
        )
        self.crew.module("crew_vigia").avisar_eventos(CHIEF, 30)
        self.assertEqual({nome: self.caixa(nome) for nome in FRENTES_VIVAS}, dict.fromkeys(FRENTES_VIVAS, ""))


class FilaPorFrente(GerenteCase):
    def test_sem_frente_e_recusada_dizendo_o_comando(self):
        with self.assertRaises(self.crew.Fail) as recusa:
            self.spawn("solta")
        self.assertIn("--chefe chief-fabrica|chief-x", recusa.exception.error)
        self.assertEqual(self.nomes_na_fila(), [])

    def test_frente_que_nao_existe_e_recusada(self):
        with self.assertRaises(self.crew.Fail):
            self.com_a_frente("torta", "chief-nada")
        self.assertEqual(self.nomes_na_fila(), [])

    def test_o_chefe_de_frente_que_abre_nao_precisa_dizer_a_frente(self):
        with mock.patch.dict(os.environ, CREW_CHEFE="chief-x"):
            self.assertEqual(self.spawn("minha")["chefe"], "chief-x")

    def test_uma_de_cada_frente_por_vez_e_o_urgente_primeiro(self):
        for task, chefe in (
            ("x1", "chief-x"),
            ("x2", "chief-x"),
            ("x3", "chief-x"),
            ("pm1", "chief-pm"),
            ("pm2", "chief-pm"),
        ):
            self.com_a_frente(task, chefe)
        self.assertEqual(self.nomes_na_fila(), ["t-x1", "t-pm1", "t-x2", "t-pm2", "t-x3"])
        self.com_a_frente("dono", "chief-pm", urgente="dono")
        self.assertEqual(self.nomes_na_fila()[0], "t-dono")

    def test_a_vez_passa_para_a_frente_seguinte_de_quem_abriu(self):
        for task, chefe in (("x1", "chief-x"), ("pm1", "chief-pm")):
            self.com_a_frente(task, chefe)
        self.gerente.abriu(dict(pedido=dict(chefe="chief-x")))
        self.assertEqual(self.nomes_na_fila(), ["t-pm1", "t-x1"])

    def test_cada_chefe_so_ve_e_ordena_a_sua(self):
        for task, chefe in (("x1", "chief-x"), ("x2", "chief-x"), ("pm1", "chief-pm")):
            self.com_a_frente(task, chefe)
        with mock.patch.dict(os.environ, CREW_CHEFE="chief-x"):
            self.assertEqual([t["name"] for t in self.fila(primeiro="t-x2")], ["t-x2", "t-x1"])
            with self.assertRaises(self.crew.Fail):
                self.fila(primeiro="t-pm1")

    def test_preenche_a_frente_de_quem_ja_estava_na_fila(self):
        self.grava("chefes.json", "{}")
        self.spawn("velha")
        self.grava("chefes.json", json.dumps(dict(desde="x")))
        self.assertEqual(self.fila(frente_de=["t-velha", "chief-coletor"])[0]["chefe"], "chief-coletor")
        self.assertEqual(self.chefes.dono_de("t-velha"), "chief-coletor")


class SoExcecaoAcorda(GerenteCase):
    def excecoes(self, folga, minutos, saiu=False):
        with self.daqui_a(minutos):
            self.gerente.excecoes([dict(name="t-x", espera="por quê")], saiu, dict(folga=folga, motivo="memória"))
        self.crew.module("crew_vigia").avisar_eventos(CHIEF, 30)

    def test_fila_parada_30_min_com_folga_avisa_o_gerente_uma_vez_e_sobe_depois_de_15(self):
        self.excecoes(True, 0)
        self.excecoes(True, 29)
        self.assertEqual(self.caixa("chief-atencao"), "")
        self.excecoes(True, 31)
        self.excecoes(True, 33)
        self.assertEqual(self.caixa("chief-atencao").count("Fila parada há 31 min"), 1)
        self.assertEqual(self.caixa("chief"), "")
        self.excecoes(True, 47)
        self.excecoes(True, 70)
        self.assertEqual(self.caixa("chief").count("Avisei o chief-atencao"), 1)

    def test_fila_que_andou_zera_a_contagem(self):
        self.excecoes(True, 0)
        self.excecoes(True, 20, saiu=True)
        self.excecoes(True, 31)
        self.assertEqual(self.caixa("chief-atencao"), "")

    def test_maquina_cheia_por_uma_hora_avisa_o_gerente(self):
        self.excecoes(False, 0)
        self.excecoes(False, 59)
        self.assertEqual(self.caixa("chief-atencao"), "")
        self.excecoes(False, 61)
        self.assertIn("máquina cheia há 61 min", self.caixa("chief-atencao"))

    def test_fila_pesada_sem_avanco_avisa_o_gerente_e_nao_so_a_frente_do_primeiro(self):
        self.chefes.anotar("chefes.jsonl", dict(worker="t-x", chefe="chief-x"))
        self.add_events([dict(kind="espera_pesada", worker="t-x", texto="fila pesada sem avanço, de t-x, t-pm")])
        self.crew.module("crew_vigia").avisar_eventos(CHIEF, 30)
        self.assertIn("de t-x, t-pm", self.caixa("chief-atencao"))
        self.assertEqual(self.caixa("chief-x"), "")


class PorFrente(GerenteCase):
    def test_video_agendado_vai_ao_youtube(self):
        self.grava("chief-youtube.json", json.dumps(dict(state="idle", pid=os.getpid(), turns=1)))
        self.assertEqual(self.chefes.caixa_do_recado("chief", "vídeo agendado: SUBIU"), "chief-youtube")

    def conflito(self, *prs):
        texto = self.crew.module("crew_vigia").TEXTOS_COM_DADOS["pr_conflito"](dict(prs=prs))
        self.crew.module("crew_vigia").avisar(
            CHIEF, [dict(kind="pr_conflito", worker="autoatualiza", prs=list(prs), texto="PR em conflito: " + texto)]
        )

    def test_pr_em_conflito_vai_a_frente_dona_de_cada_uma(self):
        self.conflito(
            dict(repo="home-repo", pr=1, arquivos=["a.py"]), dict(repo="PerpetualMiner", pr=2, arquivos=["b.py"])
        )
        self.assertIn("home-repo#1", self.caixa("chief-fabrica"))
        self.assertNotIn("PerpetualMiner#2", self.caixa("chief-fabrica"))
        self.assertIn("PerpetualMiner#2", self.caixa("chief-pm"))
        self.assertNotIn("home-repo#1", self.caixa("chief-pm"))

    def test_dois_conflitos_na_mesma_caixa_nao_se_sobrescrevem_e_linhas_iguais_viram_uma(self):
        self.conflito(dict(repo="home-repo", pr=1, arquivos=["a.py"]))
        self.conflito(dict(repo="home-repo", pr=3, arquivos=["c.py"]))
        linhas = self.caixa("chief-fabrica").splitlines(True) + ["recado igual\n", "recado igual\n"]
        saida = self.crew.module("crew_vigia").entregar(linhas)
        self.assertIn("home-repo#1", saida)
        self.assertIn("home-repo#3", saida)
        self.assertEqual(saida.count("recado igual"), 1)
        self.assertIn("recado igual (2 vezes)", saida)
