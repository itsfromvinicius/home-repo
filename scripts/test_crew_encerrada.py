import json
import os
import subprocess
import sys
import types
import unittest
from unittest.mock import patch

from scripts import secondmates
from scripts.test_crew_conversa import ConversaCase

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import crew_painel

PAINEL = "w4:p1"
RETOMAR = "crew.py retomar t-job"


class Encerrada(ConversaCase):
    def setUp(self):
        super().setUp()
        self.add_worker(state="idle", turns=3)
        self.ask()

    def tell(self):
        return self.crew.cmd_tell(types.SimpleNamespace(name="t-job", message="oi"))

    def responder(self):
        return self.crew.cmd_answer(types.SimpleNamespace(id="P1", answer="sim"))

    def voltou_ao_shell(self):
        self.herdr.panes[PAINEL]["agent"] = None

    def leitura_falha(self):
        def falhar(*args):
            raise self.crew.Fail("pane", "socket fechado")

        self.herdr.handlers["pane", "get"] = falhar

    def nada_digitado(self):
        self.assertFalse(self.herdr.typed)
        self.assertFalse(self.herdr.sent)

    def status(self):
        with patch.object(self.crew, "ensure_watcher"):
            return self.crew.cmd_status(types.SimpleNamespace(all=False))["workers"][0]["state"]

    def test_pi_vivo_recebe_o_recado(self):
        self.assertTrue(self.responder()["delivered"])
        self.assertEqual(len(self.herdr.sent[PAINEL]), 1)

    def test_shell_nao_recebe_o_recado_e_a_resposta_diz_como_retomar(self):
        self.voltou_ao_shell()
        volta = self.responder()
        self.assertFalse(volta["delivered"])
        self.assertIn(RETOMAR, volta["note"])
        self.assertEqual(self.crew.decisions()["P1"]["entrega"], "voltou")
        with self.assertRaisesRegex(self.crew.Fail, RETOMAR):
            self.tell()
        self.assertNotIn("told", self.kinds())
        self.nada_digitado()

    def test_envio_sem_meta_tambem_confere_o_painel(self):
        self.voltou_ao_shell()
        for texto in ("aviso", None):
            with self.assertRaisesRegex(self.crew.Fail, RETOMAR):
                self.crew.send("prompt", PAINEL, texto)
        self.nada_digitado()

    def test_outro_agente_no_painel_nao_e_um_pi(self):
        self.herdr.panes[PAINEL]["agent"] = "claude"
        with self.assertRaisesRegex(self.crew.Fail, "gone"):
            self.tell()
        self.nada_digitado()

    def test_leitura_do_painel_que_falhou_nao_digita_nem_marca(self):
        self.leitura_falha()
        for enviar in (self.tell, self.responder, lambda: self.crew.send("prompt", PAINEL, "aviso")):
            with self.assertRaisesRegex(self.crew.Fail, "nada foi digitado"):
                enviar()
        self.assertEqual(self.crew.decisions()["P1"]["status"], "open")
        self.nada_digitado()

    def test_resposta_ilegivel_do_herdr_nao_digita(self):
        self.herdr.handlers["pane", "get"] = lambda *a: "lixo"
        with self.assertRaisesRegex(self.crew.Fail, "nada foi digitado"):
            self.tell()
        self.nada_digitado()

    def test_herdr_atrasado_em_reconhecer_o_pi_e_esperado(self):
        vistos = []

        def demorar(*args):
            vistos.append(1)
            agente = "pi" if len(vistos) > 2 else None
            return {"result": {"pane": dict(pane_id=PAINEL, agent=agente)}}

        self.herdr.handlers["pane", "get"] = demorar
        self.crew.send("prompt", PAINEL, "aviso")
        self.assertEqual(self.herdr.sent[PAINEL], ["aviso"])

    def test_sessao_encerrada_aparece_uma_vez_e_nao_como_parada(self):
        self.add_worker(state="idle", turns=3, at="2020-01-01T00:00:00+00:00")
        self.voltou_ao_shell()
        self.watch(rounds=3)
        kinds = self.kinds()
        self.assertEqual(kinds.count("session_ended"), 1)
        for outro in ("stalled", "stopped", "gone"):
            self.assertNotIn(outro, kinds)
        avisos = " ".join(self.avisos())
        self.assertIn("sessão encerrada", avisos)
        self.assertIn(RETOMAR, avisos)
        self.assertEqual(self.status(), "ended")
        self.assertIn(RETOMAR, self.board_text().split("## Com problema")[1])

    def test_pid_morto_e_sessao_encerrada_sem_causa_repetida(self):
        morto = subprocess.Popen([sys.executable, "-c", ""])
        morto.wait()
        meta = self.crew.read_meta("t-job")
        with open(meta["state_file"], "w") as f:
            json.dump(dict(state="working", turns=3, at="2020-01-01T00:00:00+00:00", pid=morto.pid), f)
        self.watch(rounds=2)
        self.assertEqual(self.kinds().count("session_ended"), 1)
        self.assertNotIn("stopped", self.kinds())

    def test_pi_que_saiu_avisando_nao_e_painel_fechado(self):
        self.add_worker(state="gone")
        self.voltou_ao_shell()
        self.assertEqual(self.status(), "ended")
        self.herdr.panes[PAINEL]["alive"] = False
        self.assertEqual(self.status(), "gone")

    def test_leitura_que_falha_depois_nao_repete_o_aviso(self):
        self.voltou_ao_shell()
        self.watch()
        ler = self.herdr.pane_get
        self.herdr.handlers["pane", "get"] = lambda step, *a: ler(step, *a) if a[2] != PAINEL else {}
        self.watch()
        self.herdr.handlers["pane", "get"] = ler
        self.watch()
        self.assertEqual(self.kinds().count("session_ended"), 1)

    def gravar_estado(self, **campos):
        meta = self.crew.read_meta("t-job")
        with open(meta["state_file"], "w") as f:
            json.dump(dict(dict(state="idle", turns=3, at=self.crew.now()), **campos), f)
        return meta

    def test_leitura_com_erro_alternada_nao_repete_nem_vira_painel_fechado(self):
        ler = self.herdr.pane_get

        def falhar(step, *args):
            if args[2].startswith("w5:"):
                raise self.crew.Fail(step, "socket fechado")
            return ler(step, *args)

        for estado in ("idle", "gone"):
            with self.subTest(estado=estado):
                self.add_worker(name=estado, pane="w5:" + estado, state=estado, agent=None)
                for leitura in (ler, falhar, ler, falhar, ler):
                    self.herdr.handlers["pane", "get"] = leitura
                    self.watch()
                tipos = [e["kind"] for e in self.events() if e["worker"] == estado]
                self.assertEqual((tipos.count("session_ended"), tipos.count("gone")), (1, 0))

    def test_pid_vivo_nao_e_encerrado_quando_o_herdr_nao_ve_o_agente(self):
        self.gravar_estado(pid=os.getpid())
        for agente in (None, "pi", None):
            self.herdr.panes[PAINEL]["agent"] = agente
            self.watch()
        self.assertNotIn("session_ended", self.kinds())
        self.assertEqual(self.status(), "idle")

    def test_time_mostra_encerrada_sem_prometer_contexto_e_some_quando_o_pi_volta(self):
        self.voltou_ao_shell()
        self.watch()
        sessao = dict(contexto=1000, compacta_em=5000)

        def linha():
            with patch.object(crew_painel, "sessao_do", return_value=sessao):
                return crew_painel.painel([self.crew.read_meta("t-job")], {}, self.state)

        self.assertIn("sessão encerrada", linha())
        self.assertNotIn("faltam", linha())
        self.gravar_estado(pid=os.getpid())
        self.assertNotIn("sessão encerrada", linha())
        self.assertIn("faltam", linha())
        self.gravar_estado(state="gone", pid=os.getpid())
        self.assertIn("sessão encerrada", linha())

    def test_secondmate_encerrado_nao_esta_no_ar(self):
        self.add_worker(name="mate", pane="w6:p1", repo="Nova-AI", type="secondmate", state="idle")
        vigia = self.crew.module("secondmate_vigia")
        pedido = types.SimpleNamespace(repos=["Nova-AI"], pedido=None, dry_run=True)
        with patch.object(secondmates, "crew", self.crew):
            self.assertIn("Nova-AI", vigia.ativos())
            self.assertTrue(secondmates.cmd_ligar(pedido)["ok"])
            self.herdr.panes["w6:p1"]["agent"] = None
            self.assertEqual(vigia.ativos(), {})
            self.assertEqual(secondmates.cmd_ligar(pedido)["secondmates"]["Nova-AI"]["caido"], "mate")

    def test_recusa_sem_pi_nao_trava_as_perguntas_seguintes(self):
        meta = self.crew.read_meta("t-job")
        self.voltou_ao_shell()
        linhas = "".join(json.dumps(dict(question=q, para="dono")) + "\n" for q in ("ruim", "boa"))

        def freio(para, pergunta, motivo):
            if pergunta == "ruim":
                raise self.crew.Fail("ask", "recusada")

        remoto = self.crew.remote()
        with patch.object(self.crew.module("crew_conversa"), "freio", freio):
            remoto.register_asks(meta, linhas)
            self.assertIn("boa", [d["question"] for d in self.crew.decisions().values()])
            self.assertEqual(self.kinds().count("recusa_nao_entregue"), 1)
            self.leitura_falha()
            with self.assertRaisesRegex(self.crew.Fail, "nada foi digitado"):
                remoto.register_asks(meta, linhas + linhas)
        self.nada_digitado()

    def test_como_retomar_em_outra_maquina_e_no_agy(self):
        como = self.crew.module("crew_encerrada").como_retomar
        meta = self.crew.read_meta("t-job")
        for campos in (dict(host="vps"), dict(model="agy/x")):
            self.assertIn("close t-job", como(dict(meta, **campos)))
        self.assertIn(RETOMAR, como(meta))


if __name__ == "__main__":
    unittest.main()
