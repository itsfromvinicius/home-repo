import importlib.util
import json
import os
import subprocess
import types
from unittest import mock

from scripts.test_crew import CHIEF
from scripts.test_crew_fila_sem_painel import VpsDeMentira

MORTO = "w1:p9"
NOVO = "w1:pB"


class VigiaNasceNoPainelDoChief(VpsDeMentira):
    def crew_de_verdade(self):
        spec = importlib.util.spec_from_file_location("crew_de_verdade", self.crew.__file__)
        crew = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(crew)
        return crew

    def ambiente_do_filho(self, chief):
        crew = self.crew_de_verdade()
        with mock.patch.object(subprocess, "Popen", return_value=types.SimpleNamespace(pid=7)) as abrir:
            crew.start_watcher(chief)
        return abrir.call_args.kwargs["env"]

    def test_o_filho_recebe_o_painel_do_chief_e_nao_o_de_quem_o_abriu(self):
        os.environ["HERDR_PANE_ID"] = MORTO
        self.assertEqual(self.ambiente_do_filho(CHIEF)["HERDR_PANE_ID"], CHIEF)

    def test_o_vigia_da_maquina_nao_inventa_painel(self):
        os.environ["HERDR_PANE_ID"] = MORTO
        self.assertEqual(self.ambiente_do_filho("maquina")["HERDR_PANE_ID"], MORTO)

    def test_so_a_maquina_fica_sem_painel_qualquer_que_seja_o_nome_do_painel(self):
        painel = self.crew.module("crew_coracao").painel_do_chief
        self.assertEqual(
            [painel(c) for c in ("a1:p1", "maquina", "w1:p1")],
            [dict(HERDR_PANE_ID="a1:p1"), {}, dict(HERDR_PANE_ID="w1:p1")],
        )

    def test_a_batida_troca_o_painel_e_sem_chief_deixa_o_que_estava(self):
        coracao = self.crew.module("crew_coracao").Coracao(CHIEF)
        os.environ["HERDR_PANE_ID"] = MORTO
        coracao.bater(None)
        self.assertEqual(os.environ["HERDR_PANE_ID"], MORTO)
        coracao.bater(NOVO)
        self.assertEqual(os.environ["HERDR_PANE_ID"], NOVO)

    def test_o_filho_nao_herda_quem_era_o_worker_nem_a_frente(self):
        de_quem_abriu = dict(
            CREW_AGENT_NAME="t-x",
            TIME_STATE_FILE="x",
            CREW_CHEFE="chief-x",
            TIME_PROJETO="p",
        )
        with mock.patch.dict(os.environ, de_quem_abriu):
            self.assertEqual(set(de_quem_abriu) & set(self.ambiente_do_filho(CHIEF)), set())

    def test_vigia_com_painel_morto_no_ambiente_abre_a_tarefa_da_fila(self):
        self.encher("um")
        os.environ["HERDR_PANE_ID"] = MORTO
        self.watch()
        self.assertEqual((self.abertos(), self.nomes_na_fila()), (["t-um"], []))

    def test_quando_o_chief_muda_de_painel_a_fila_usa_o_novo(self):
        self.encher("um")
        self.herdr.panes[NOVO] = dict(self.herdr.panes[CHIEF])
        self.crew.module("crew_chief").seguir = lambda painel: NOVO
        self.watch()
        self.assertEqual(os.environ["HERDR_PANE_ID"], NOVO)
        self.assertEqual(self.abertos(), ["t-um"])


class HerdrQueNaoResponde(VpsDeMentira):
    def avisos_de_falha(self):
        return [e for e in self.crew.read_events() if e["kind"] == "fila_falha"]

    def painel(self, vivo):
        self.herdr.panes[os.environ["HERDR_PANE_ID"]]["alive"] = vivo

    def test_a_terceira_falha_seguida_avisa_uma_vez_com_a_causa(self):
        self.encher("um")
        self.painel(False)
        self.rodadas(2)
        self.assertEqual(self.avisos_de_falha(), [])
        self.rodadas(3)
        (aviso,) = self.avisos_de_falha()
        self.assertEqual(aviso["worker"], "t-um")
        self.assertIn("not found", aviso["texto"])
        self.assertIn("3 vezes", aviso["texto"])

    def test_abrir_zera_a_conta_e_uma_queda_nova_avisa_de_novo(self):
        self.encher("um", "dois")
        self.painel(False)
        self.rodadas(3)
        self.painel(True)
        self.rodadas()
        self.assertEqual(self.abertos(), ["t-um"])
        self.dar_por_fechada("t-um")
        self.painel(False)
        self.rodadas(2)
        self.assertEqual(len(self.avisos_de_falha()), 1)
        self.rodadas()
        self.assertEqual(len(self.avisos_de_falha()), 2)

    def test_cada_maquina_tem_a_sua_conta(self):
        abridor, tarefa = self.crew.module("crew_fila_abrir"), dict(name="t-um")
        for host in ("local", "local", "vps", "vps"):
            abridor.contar_quedas(tarefa, host, "caiu")
        self.assertEqual(self.avisos_de_falha(), [])
        abridor.contar_quedas(tarefa, "vps", "caiu")
        (aviso,) = self.avisos_de_falha()
        self.assertIn("em vps", aviso["texto"])

    def test_o_herdr_da_vps_caido_tres_vezes_avisa_com_a_maquina(self):
        self.encher("um", host="vps")
        self.remoto.workspace_tab = self.cair_no("pane", "herdr server is not running")
        self.rodadas(2)
        self.assertEqual(self.avisos_de_falha(), [])
        self.rodadas(2)
        (aviso,) = self.avisos_de_falha()
        self.assertIn("em vps", aviso["texto"])
        self.assertIn("server is not running", aviso["texto"])

    def test_erro_do_repo_ou_da_tarefa_na_vps_nao_conta(self):
        self.encher("um", host="vps")
        self.remoto.create_worktree = self.cair_no("worktree", "invalid reference")
        self.rodadas(4)
        self.assertEqual(self.avisos_de_falha(), [])

    def test_so_a_falha_do_worktree_nao_deixa_sobra(self):
        abridor, sobras = self.crew.module("crew_fila_abrir"), {}
        for passo in ("agent", "worktree", "zip"):
            tarefa = dict(name="t-um")
            abridor.devolver(tarefa, passo, "caiu")
            sobras[passo] = tarefa["sobra"]
        self.assertEqual(sobras, {"agent": True, "worktree": False, "zip": True})

    def cair_no(self, passo, erro):
        def cair(*argumentos):
            raise self.crew.Fail(passo, erro)

        return cair

    def test_falha_de_rede_nao_conta_como_falha_do_herdr(self):
        self.encher("um")
        self.tirar_o_github()
        self.rodadas(4)
        self.assertEqual(self.avisos_de_falha(), [])

    def test_o_aviso_acorda_quem_cuida_da_fila_com_o_texto(self):
        aviso = dict(kind="fila_falha", worker="t-um", texto="a Fila não abre: w1:p9 not found")
        vigia = self.crew.module("crew_vigia")
        self.assertIn(
            "w1:p9 not found",
            json.dumps(vigia.agrupar([aviso], set(), {}), ensure_ascii=False),
        )
        self.assertFalse(self.crew.module("crew_rotina").calado(aviso))
        self.assertIn("fila_falha", self.crew.module("crew_gerente").EXCECOES)
