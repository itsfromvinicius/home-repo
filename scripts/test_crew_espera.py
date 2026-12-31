import json
import os
import signal
import subprocess
import sys
import time
import unittest
from unittest import mock

from scripts.test_crew import CrewCase, minutes_ago, utc_minutes_ago

VIGILANTE, AVISADO, RODADA = 900, 901, 902


class Fila(CrewCase):
    def setUp(self):
        super().setUp()
        self.agora = time.time()
        self.clock.time = lambda: self.agora
        self.processos = {}
        self.memoria = 4.0
        pesado, avise = self.crew.module("crew_pesado"), self.crew.module("crew_avise")
        self.falsificar(pesado, "memoria_livre_gib", lambda: self.memoria)
        self.falsificar(self.crew.module("crew_coletas"), "em_andamento", lambda: [])
        self.falsificar(avise, "vivo", lambda visto: visto["pid"] in self.processos)
        self.falsificar(self.crew.module("crew_orfas"), "commit_mais_antigo", lambda meta: self.agora - 3600)
        try:
            espera = self.crew.module("crew_espera")
        except FileNotFoundError:
            return
        self.falsificar(espera, "processo", self.processos.get)

    def falsificar(self, modulo, nome, falso):
        patch = mock.patch.object(modulo, nome, falso)
        patch.start()
        self.addCleanup(patch.stop)

    def processo(self, pid, pai=1, nasceu=None):
        self.processos[pid] = (self.agora - 7200 if nasceu is None else nasceu, pai)

    def ficha(self, ident="f1", estado="espera", minutos=40, pid=RODADA, **campos):
        pesado = self.crew.module("crew_pesado")
        os.makedirs(pesado.pasta(), exist_ok=True)
        ficha = dict(
            id=ident,
            pid=pid,
            em=self.agora - minutos * 60,
            estado=estado,
            prioridade="normal",
            comando="python",
            worker="t-job",
        )
        ficha.update(campos)
        pesado.gravar(ficha)
        return os.path.join(pesado.pasta(), ident + ".json")

    def avise(self, meta, minutos=40, **campos):
        avise = self.crew.module("crew_avise")
        os.makedirs(avise.pasta(), exist_ok=True)
        self.processo(VIGILANTE)
        self.processo(AVISADO, VIGILANTE)
        self.processo(RODADA, AVISADO)
        ficha = dict(
            id="a1",
            nome="prova",
            limite=90,
            em=minutes_ago(minutos),
            worker="t-job",
            started=meta["started"],
            vigilante=dict(pid=VIGILANTE),
            filho=dict(pid=AVISADO),
        )
        ficha.update(campos)
        avise.gravar(ficha)

    def ocioso(self, **campos):
        return self.add_worker(state="idle", turns=3, at=utc_minutes_ago(41), **campos)

    def parado(self, meta):
        with mock.patch.object(self.crew, "has_own_commit", return_value=False):
            return self.crew.snapshot(meta, False, 20)["stalled"]

    def tipos(self, tipo):
        return [e for e in self.events() if e["kind"] == tipo]


class EsperaLegitima(Fila):
    def test_ocioso_na_fila_com_avise_vivo_nao_e_parado(self):
        meta = self.ocioso()
        self.ficha()
        self.avise(meta)
        self.assertFalse(self.parado(meta))

    def test_trabalhando_com_a_fila_na_tela_nao_e_parado(self):
        meta = self.add_worker(at=utc_minutes_ago(30))
        self.ficha()
        self.processo(RODADA)
        self.herdr.screen = "\n $ python scripts/crew.py pesado -- x\n\n Elapsed 25m 16s\n"
        marca = self.crew.module("crew_alarmes").progresso(meta, dict(at=minutes_ago(25)), self.herdr.screen)
        with open(os.path.join(self.state, "t-job", "watch.json"), "w") as f:
            json.dump(dict(progress=dict(marca, at=minutes_ago(25))), f)
        self.assertFalse(self.parado(meta))

    def test_turno_travado_noutro_comando_avisa_mesmo_com_avise_na_fila(self):
        meta = self.add_worker(at=utc_minutes_ago(60))
        self.ficha()
        self.avise(meta)
        self.herdr.screen = "\n $ npm test\n\n Elapsed 60m 16s\n"
        marca = self.crew.module("crew_alarmes").progresso(meta, dict(at=minutes_ago(60)), self.herdr.screen)
        with open(os.path.join(self.state, "t-job", "watch.json"), "w") as f:
            json.dump(dict(progress=dict(marca, at=minutes_ago(60))), f)
        self.assertTrue(self.parado(meta))

    def test_sem_avise_o_ocioso_na_fila_continua_parado(self):
        meta = self.ocioso()
        self.ficha()
        self.processo(RODADA)
        self.assertTrue(self.parado(meta))

    def test_avise_que_nao_vale_nao_esconde(self):
        meta = self.ocioso()
        self.ficha()
        for caso in (
            dict(worker="outro"),
            dict(started=minutes_ago(999)),
            dict(limite=30),
            dict(desfecho="acabou"),
            dict(filho=dict(pid=555)),
            dict(vigilante=dict(pid=556)),
        ):
            with self.subTest(caso):
                self.avise(meta, **caso)
                self.assertTrue(self.parado(meta))

    def test_avise_de_outra_prova_nao_vale(self):
        meta = self.ocioso()
        self.ficha()
        self.avise(meta)
        self.processo(RODADA, 1)
        self.assertTrue(self.parado(meta))

    def test_reserva_orfa_ou_pid_reutilizado_continua_parado_e_nao_e_apagada(self):
        meta = self.ocioso()
        caminho = self.ficha()
        self.avise(meta)
        for nasceu in (None, self.agora):
            with self.subTest(nasceu=nasceu):
                if nasceu is None:
                    del self.processos[RODADA]
                else:
                    self.processo(RODADA, AVISADO, nasceu)
                self.assertTrue(self.parado(meta))
                self.assertTrue(os.path.exists(caminho))

    def test_o_aviso_de_parado_diz_que_a_reserva_ficou_orfa(self):
        self.ocioso()
        self.ficha()
        with mock.patch.object(self.crew, "has_own_commit", return_value=False):
            self.watch()
        self.assertIn("a reserva dele na fila pesada ficou órfã", "".join(self.told_chief()))
        self.assertNotIn("órfã", self.crew.module("crew_espera").detalhe("t-outro", {}))

    def test_barreira_vez_do_leve_nao_conta(self):
        meta = self.ocioso()
        self.ficha("f1-vez")
        self.avise(meta)
        self.assertIsNone(self.crew.module("crew_espera").aguardando(meta))

    def test_worker_de_outra_maquina_mantem_o_aviso(self):
        meta = self.ocioso()
        self.ficha()
        self.avise(meta)
        self.assertIsNone(self.crew.module("crew_espera").aguardando(dict(meta, host="vps")))

    def test_codigo_sem_pr_espera_a_fila(self):
        meta = self.ocioso()
        self.ficha()
        self.avise(meta)
        orfas = self.crew.module("crew_orfas")
        with mock.patch.object(orfas, "tem_pr_na_branch", return_value=False):
            self.assertFalse(orfas.codigo_sem_pr(meta, self.agora))
            del self.processos[VIGILANTE]
            self.assertTrue(orfas.codigo_sem_pr(meta, self.agora))

    def test_codigo_sem_pr_espera_a_rodada_so_ate_o_prazo(self):
        meta = self.ocioso()
        self.avise(meta)
        orfas = self.crew.module("crew_orfas")
        with mock.patch.object(orfas, "tem_pr_na_branch", return_value=False):
            for minutos, avisa in ((30, False), (31, True)):
                with self.subTest(minutos):
                    self.ficha(estado="roda", comeco=self.agora - minutos * 60)
                    self.assertEqual(orfas.codigo_sem_pr(meta, self.agora), avisa)

    def test_a_mesa_nao_mostra_quem_esta_na_fila_como_problema(self):
        meta = self.ocioso()
        self.ficha()
        self.avise(meta)
        with mock.patch.object(self.crew, "has_own_commit", return_value=False):
            snap = self.crew.snapshot(meta, False, 20)
        mesa = self.crew.module("crew_mesa_texto")
        self.assertEqual(mesa.grupo_de(meta, snap, []), "running")
        grupos = dict(running=[dict(meta, _snap=snap)], review=[], trouble=[])
        self.assertIn("parado, esperando a rodada pesada", "\n".join(mesa.linhas_dos_workers(grupos)))


class ProcessosDeVerdade(CrewCase):
    def test_a_rodada_descende_do_avise_e_some_quando_ele_morre(self):
        meta = self.add_worker()
        espera, avise, pesado = map(self.crew.module, ("crew_espera", "crew_avise", "crew_pesado"))
        neto = "import subprocess; p = subprocess.Popen(['sleep', '30']); print(p.pid, flush=True); p.wait()"
        filho = subprocess.Popen([sys.executable, "-c", neto], stdout=subprocess.PIPE, text=True)
        self.addCleanup(filho.stdout.close)
        pid = int(filho.stdout.readline())
        os.makedirs(avise.pasta(), exist_ok=True)
        os.makedirs(pesado.pasta(), exist_ok=True)
        avise.gravar(
            dict(
                id="a1",
                nome="prova",
                limite=90,
                em=minutes_ago(1),
                worker="t-job",
                started=meta["started"],
                vigilante=avise.processo(os.getpid()),
                filho=avise.processo(filho.pid),
            )
        )
        pesado.gravar(dict(id="f1", pid=pid, em=time.time(), estado="espera", prioridade="normal", worker="t-job"))
        try:
            self.assertEqual(espera.aguardando(meta)["situacao"], "espera")
        finally:
            os.kill(pid, signal.SIGKILL)
            filho.wait(10)
        self.assertIsNone(espera.aguardando(meta))
        self.assertEqual([ficha["situacao"] for ficha in espera.situacao()], ["orfa"])


class Execucao(Fila):
    def rodando(self, minutos):
        meta = self.ocioso()
        self.ficha(estado="roda", comeco=self.agora - minutos * 60)
        self.avise(meta)
        return meta

    def test_rodada_recente_nao_e_parada(self):
        self.assertFalse(self.parado(self.rodando(5)))

    def test_o_prazo_da_rodada_inclui_o_minuto_30(self):
        self.assertFalse(self.parado(self.rodando(30)))
        self.assertTrue(self.parado(self.rodando(31)))

    def test_erro_ou_agente_que_nao_e_o_pi_nao_ganha_a_folga_da_fila(self):
        espera = self.crew.module("crew_espera")
        veredito = dict(stalled=True, sem_avanco=41)
        for snap in (dict(cause="erro do provedor", not_pi=False), dict(cause=None, not_pi=True)):
            with self.subTest(snap):
                self.assertEqual(espera.com_a_fila(snap, dict(situacao="espera"), veredito, 30), veredito)

    def test_rodada_longa_sem_avanco_avisa_uma_vez_dizendo_que_roda(self):
        self.rodando(35)
        with mock.patch.object(self.crew, "has_own_commit", return_value=False):
            self.watch(rounds=3)
        (aviso,) = self.tipos("stalled")
        self.assertIn("último avanço há 35 min", aviso["detalhe"])
        self.assertIn("rodada pesada rodando há 35 min", "".join(self.told_chief()))


class ErrosContinuam(Fila):
    def test_parou_por_erro_sumiu_e_nunca_comecou_com_ficha_viva(self):
        meta = self.add_worker(state="idle", turns=0, at=utc_minutes_ago(41))
        self.ficha()
        self.avise(meta)
        self.falsificar(self.crew.module("crew_causa"), "da_parada", lambda seen: "erro do provedor")
        self.watch()
        self.assertEqual((len(self.tipos("never_started")), len(self.tipos("stopped"))), (1, 1))
        self.herdr.panes["w4:p1"]["alive"] = False
        self.watch()
        self.assertEqual(len(self.tipos("gone")), 1)


class SemCapacidade(Fila):
    def setUp(self):
        super().setUp()
        self.processo(RODADA)
        self.processo(VIGILANTE)

    def rodada(self):
        self.crew.module("crew_espera").rodada()
        return self.tipos("espera_pesada")

    def test_antes_do_prazo_nao_avisa(self):
        self.ficha(minutos=29)
        self.assertEqual(self.rodada(), [])

    def test_no_minuto_30_avisa(self):
        self.ficha(minutos=30)
        self.assertEqual(len(self.rodada()), 1)

    def test_coleta_em_andamento_e_a_causa(self):
        self.memoria = 99
        self.ficha()
        self.falsificar(self.crew.module("crew_coletas"), "em_andamento", lambda: ["radar.service"])
        self.assertEqual([e["causa"] for e in self.rodada()], ["coleta ou post em andamento"])

    def test_rodada_que_acabou_entre_duas_leituras_conta_como_avanco(self):
        self.ficha(minutos=45)
        self.crew.emit("pesado", "t-outro", maquina="pc")
        self.assertEqual(len(self.rodada()), 1)
        self.crew.emit("pesado", "t-outro")
        self.assertEqual(len(self.rodada()), 1)
        self.agora += 31 * 60
        self.assertEqual(len(self.rodada()), 2)

    def test_o_leve_so_espera_por_vaga_ou_pelo_piso_dele(self):
        leve = self.ficha(estado="espera_leve", leve=True)
        self.assertEqual([e["causa"] for e in self.rodada()], ["há vaga e memória, e a fila não anda"])
        self.ficha("r1", "roda", comeco=self.agora - 3600, pid=VIGILANTE)
        self.assertEqual(self.rodada()[-1]["causa"], "sem vaga")
        self.memoria = 2.2
        self.assertEqual(self.rodada()[-1]["causa"], "memória abaixo do piso")
        os.remove(leve)

    def test_com_pesado_e_leve_esperando_a_causa_e_a_do_pesado(self):
        self.ficha("f1", "espera_leve", 50, leve=True)
        self.ficha("f2", minutos=40)
        self.assertEqual([e["causa"] for e in self.rodada()], ["memória abaixo do piso"])

    def test_um_aviso_por_causa_para_todas_as_esperas(self):
        self.ficha("f1", minutos=45)
        self.ficha("f2", minutos=31, worker="t-outro")
        self.rodada()
        (aviso,) = self.rodada()
        for pedaco in ("2 esperas", "há 45 min", "memória", "t-job", "t-outro"):
            self.assertIn(pedaco, aviso["texto"])

    def test_causa_nova_avisa_e_a_que_volta_nao(self):
        self.ficha()
        self.ficha("r1", "roda", comeco=self.agora - 3600, pid=VIGILANTE)
        self.ficha("r2", "roda", comeco=self.agora - 3600, pid=VIGILANTE)
        self.ficha("r3", "roda", comeco=self.agora - 3600, pid=VIGILANTE)
        self.rodada()
        self.memoria = 99
        self.rodada()
        self.memoria = 4
        self.assertEqual([e["causa"] for e in self.rodada()], ["memória abaixo do piso", "sem vaga"])

    def test_reserva_orfa_com_filho_vivo_e_dita_como_causa(self):
        self.memoria = 99
        self.ficha()
        for ident in ("r1", "r2", "r3"):
            self.ficha(ident, "roda", comeco=self.agora - 3600, pid=555, filho=os.getpid())
        self.assertEqual([e["causa"] for e in self.rodada()], ["reserva órfã segura a vaga"])

    def test_reserva_orfa_sem_filho_nao_segura_vaga(self):
        self.memoria = 99
        self.ficha()
        for ident in ("r1", "r2", "r3"):
            self.ficha(ident, "roda", comeco=self.agora - 3600, pid=555)
        self.assertEqual([e["causa"] for e in self.rodada()], ["há vaga e memória, e a fila não anda"])

    def test_o_limite_e_o_de_quem_esta_na_frente(self):
        self.memoria = 99
        self.ficha("r1", "roda", comeco=self.agora - 3600, pid=VIGILANTE)
        self.ficha("f2", minutos=35)
        frente = self.ficha("f1", minutos=45, limite=1, sem_vaga_desde=self.agora - 2400)
        self.assertEqual([e["causa"] for e in self.rodada()], ["sem vaga"])
        os.remove(frente)
        self.assertEqual([e["causa"] for e in self.rodada()], ["sem vaga", "há vaga e memória, e a fila não anda"])

    def test_rodada_que_comeca_rearma_e_recomeca_o_prazo(self):
        self.ficha()
        self.rodada()
        roda = self.ficha("r1", "roda", comeco=self.agora, pid=VIGILANTE)
        self.assertEqual(len(self.rodada()), 1)
        os.remove(roda)
        self.agora += 29 * 60
        self.assertEqual(len(self.rodada()), 1)
        self.agora += 2 * 60
        self.assertEqual(len(self.rodada()), 2)

    def test_fila_que_esvazia_rearma(self):
        caminho = self.ficha()
        self.rodada()
        os.remove(caminho)
        self.rodada()
        self.ficha()
        self.assertEqual(len(self.rodada()), 2)

    def test_o_vigia_leva_o_aviso_ao_chief(self):
        self.ficha()
        self.watch(rounds=2)
        self.assertEqual("".join(self.told_chief()).count("fila pesada sem avanço"), 1)


class RelatorioAntigo(Fila):
    def com_ordem_depois_do_relatorio(self, minutos_da_ordem=200):
        meta = self.add_worker(state="idle", turns=3, at=utc_minutes_ago(200))
        with open(meta["report"], "w") as f:
            f.write("pronto")
        antes = self.agora - 300 * 60
        os.utime(meta["report"], (antes, antes))
        ordem = dict(at=minutes_ago(minutos_da_ordem), kind="told", worker="t-job", message="refaça")
        with open(os.path.join(self.state, "events.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(ordem) + "\n")
        return meta

    def test_sem_processo_vivo_avisa(self):
        self.assertTrue(self.parado(self.com_ordem_depois_do_relatorio()))

    def test_a_mesa_diz_que_o_relatorio_e_anterior_a_ordem(self):
        meta = self.com_ordem_depois_do_relatorio()
        mesa = self.crew.module("crew_mesa_texto")
        with mock.patch.object(self.crew, "has_own_commit", return_value=False):
            snap = self.crew.snapshot(meta, False, 20)
        self.assertEqual(mesa.grupo_de(meta, snap, []), "trouble")
        self.assertIn("o relatório é anterior", mesa.por_que(dict(meta, _snap=snap)))
        os.remove(meta["report"])
        with mock.patch.object(self.crew, "has_own_commit", return_value=False):
            snap = self.crew.snapshot(meta, False, 20)
        self.assertEqual(mesa.por_que(dict(meta, _snap=snap)), "parou sem relatório e sem pedir decisão")

    def test_ordem_recente_ainda_tem_prazo(self):
        self.assertFalse(self.parado(self.com_ordem_depois_do_relatorio(5)))

    def test_com_avise_vivo_nao_avisa(self):
        meta = self.com_ordem_depois_do_relatorio()
        self.avise(meta)
        self.assertFalse(self.parado(meta))

    def test_relatorio_mais_novo_que_a_ordem_nao_avisa(self):
        meta = self.com_ordem_depois_do_relatorio()
        os.utime(meta["report"])
        self.assertFalse(self.parado(meta))


if __name__ == "__main__":
    unittest.main()
