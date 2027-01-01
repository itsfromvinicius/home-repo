import json
import threading
import types
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from scripts.test_crew_conversa import ConversaCase

PAINEL = "w4:p1"
SIM = "[chief] Pergunta P1 (qual abordagem?): sim"


class Painel(ConversaCase):
    def setUp(self):
        super().setUp()
        self.add_worker(state="idle", turns=7)
        self.ask()
        self.conversa = self.crew.module("crew_conversa")
        self.colega = self.crew.module("crew_chefes").entregar_ao_colega

    def responder(self, texto="sim", ident="P1"):
        return self.crew.cmd_answer(types.SimpleNamespace(id=ident, answer=texto))

    def tell(self):
        return self.crew.cmd_tell(types.SimpleNamespace(name="t-job", message="oi"))

    def remoto(self, **campos):
        return self.add_worker(host="vps", remote_state_file="/teste", **campos)

    def test_sobra_bloqueia_outros_remetentes_ate_conferir_a_caixa(self):
        self.herdr.handlers["pane", "send-keys"] = lambda *a: {}
        with self.assertRaisesRegex(self.crew.Fail, "Enter"):
            self.responder()
        self.herdr.handlers["pane", "send-keys"] = self.herdr.pane_send_keys
        self.herdr.typed[PAINEL] += " rascunho"
        for enviar in (
            lambda: self.responder("nao"),
            self.tell,
            lambda: self.colega("B", "t-job", "outro"),
            lambda: self.crew.send("prompt", PAINEL, "aviso"),
        ):
            with self.assertRaisesRegex(self.crew.Fail, "caixa") as erro:
                enviar()
            self.assertEqual(self.herdr.typed[PAINEL], SIM + " rascunho")
            self.assertFalse(self.herdr.sent)
        self.assertEqual(self.crew.decisions()["P1"]["status"], "open")
        marcador = Path(str(erro.exception).split()[-1])
        self.assertEqual(json.loads(marcador.read_text()), dict(worker="t-job", voltas=7))
        self.herdr.typed.clear()
        marcador.unlink()
        self.assertTrue(self.responder("nao")["delivered"])
        self.assertEqual(self.herdr.sent[PAINEL], [SIM.removesuffix("sim") + "nao"])

    def falhar_parado(self):
        self.herdr.handlers["pane", "send-keys"] = lambda *a: {}
        with self.assertRaisesRegex(self.crew.Fail, "Enter") as erro:
            self.tell()
        self.assertEqual(erro.exception.step, "prompt")
        self.herdr.handlers["pane", "send-keys"] = self.herdr.pane_send_keys
        self.herdr.typed.clear()

    def test_sobra_de_worker_que_comecou_depois_nao_bloqueia(self):
        for estado, voltas in (("working", 7), ("idle", 8)):
            with self.subTest(estado):
                self.add_worker(state="idle", turns=7)
                self.falhar_parado()
                self.add_worker(state=estado, turns=voltas)
                self.herdr.sent.clear()
                self.tell()
                self.assertEqual(self.herdr.sent[PAINEL], ["[chief] oi"])
                self.assertFalse(Path(self.conversa.marca_do_painel(PAINEL)).exists())

    def test_aviso_sem_meta_passa_so_quando_o_worker_comecou(self):
        def avisar():
            self.crew.send("prompt", PAINEL, "aviso")

        self.falhar_parado()
        with self.assertRaisesRegex(self.crew.Fail, "pendente"):
            avisar()
        self.add_worker(state="idle", turns=8)
        meta = Path(self.crew.meta_path("t-job"))
        guardada = meta.read_bytes()
        meta.unlink()
        with self.assertRaisesRegex(self.crew.Fail, "pendente"):
            avisar()
        meta.write_bytes(guardada)
        self.assertFalse(self.herdr.typed)
        avisar()
        self.assertEqual(self.herdr.sent[PAINEL], ["aviso"])

    def test_sobra_continua_sem_prova_de_que_o_worker_comecou(self):
        self.falhar_parado()
        for estado, voltas in (("idle", 7), ("idle", 0), ("starting", 7)):
            with self.subTest(estado=estado, voltas=voltas):
                self.add_worker(state=estado, turns=voltas)
                with self.assertRaisesRegex(self.crew.Fail, "pendente"):
                    self.tell()
        self.assertFalse(self.herdr.typed)

    def test_estado_sem_contagem_de_turnos_conta_como_zero(self):
        meta = self.crew.read_meta("t-job")
        Path(meta["state_file"]).write_text('{"state":"idle"}')
        self.falhar_parado()
        self.add_worker(state="idle", turns=0)
        with self.assertRaisesRegex(self.crew.Fail, "pendente"):
            self.tell()
        self.add_worker(state="idle", turns=1)
        self.herdr.sent.clear()
        self.tell()
        self.assertEqual(self.herdr.sent[PAINEL], ["[chief] oi"])

    def test_sobra_de_entrega_incerta_nao_sai_sozinha(self):
        def falha(*args):
            raise self.crew.Fail("prompt", "sem Herdr")

        self.herdr.handlers["pane", "send-keys"] = falha
        with self.assertRaisesRegex(self.crew.Fail, "incerta"):
            self.tell()
        self.add_worker(state="working", turns=8)
        with self.assertRaisesRegex(self.crew.Fail, "pendente"):
            self.tell()

    def test_fechado_antes_do_ssh(self):
        self.remoto(closed=True)
        with patch.object(self.crew.remote(), "ssh", side_effect=self.crew.Fail("ssh", "offline")) as ssh:
            volta = self.responder()
            self.assertFalse(volta["delivered"])
            self.assertIn("gone", volta["note"])
            self.assertEqual(self.crew.decisions()["P1"]["entrega"], "voltou")
            with self.assertRaisesRegex(self.crew.Fail, "gone"):
                self.tell()
            ssh.assert_not_called()
        self.assertFalse(self.herdr.typed)

    def test_queda_durante_espera_nao_insiste(self):
        enters = []

        def cair(*args):
            enters.append(args)
            self.herdr.write_state(PAINEL, "gone", 8)

        self.herdr.handlers["pane", "send-keys"] = cair
        with self.assertRaisesRegex(self.crew.Fail, "gone"):
            self.responder()
        self.assertEqual(len(enters), 1)
        self.assertEqual(self.herdr.typed[PAINEL], SIM)
        self.assertEqual(self.crew.decisions()["P1"]["entrega"], "incerta")

    def test_ssh_antes_da_colagem_reabre(self):
        self.remoto()
        with patch.object(self.crew.remote(), "ssh", side_effect=self.crew.Fail("ssh", "offline")):
            with self.assertRaisesRegex(self.crew.Fail, "offline"):
                self.responder()
        self.assertEqual(self.crew.decisions()["P1"]["status"], "open")
        self.assertFalse(self.herdr.typed)
        self.assertFalse(self.herdr.sent)
        self.add_worker(state="idle")
        self.assertTrue(self.responder()["delivered"])

    def test_erro_do_sistema_antes_da_colagem_reabre_e_chega_inteiro(self):
        with patch.object(self.crew.module("crew_encerrada"), "pi_no_painel", side_effect=OSError("disco")):
            with self.assertRaisesRegex(OSError, "disco"):
                self.responder()
            self.assertEqual(self.crew.decisions()["P1"]["status"], "open")
            revisao = self.crew.module("crew_uma_revisao")
            with patch.object(revisao, "liberar") as liberar, self.assertRaisesRegex(OSError, "disco"):
                self.tell()
            liberar.assert_called_once()
        self.assertFalse(self.herdr.typed)
        self.assertTrue(self.responder()["delivered"])

    def test_ssh_depois_do_enter_preserva_resposta_sem_repetir(self):
        self.remoto()

        def ler(*args):
            if self.herdr.sent:
                raise self.crew.Fail("ssh", "offline")
            return json.dumps(dict(state="idle", turns=7))

        self.crew.remote().ssh = ler
        with self.assertRaisesRegex(self.crew.Fail, "offline"):
            self.responder()
        p = self.crew.decisions()["P1"]
        self.assertEqual((p["status"], p["answer"], p["entrega"]), ("answered", "sim", "incerta"))
        for texto in ("sim", "nao"):
            with self.assertRaisesRegex(self.crew.Fail, "^P1: entrega incerta; .* mande por tell$"):
                self.responder(texto)
        self.assertEqual(self.herdr.sent[PAINEL], [SIM])
        self.assertNotIn("decision_answered", self.kinds())

    def test_erro_do_enter_nao_autoriza_outra_colagem(self):
        def falha(*args):
            raise self.crew.Fail("prompt", "sem Herdr")

        self.herdr.handlers["pane", "send-keys"] = falha
        with self.assertRaisesRegex(self.crew.Fail, "sem Herdr"):
            self.responder()
        self.assertEqual(self.crew.decisions()["P1"]["entrega"], "incerta")
        with self.assertRaisesRegex(self.crew.Fail, "caixa"):
            self.tell()
        self.assertEqual(self.herdr.typed[PAINEL], SIM)

    def test_remoto_nao_disputa_espelho_nem_usa_gone_antigo(self):
        meta = self.remoto(state="gone")
        caminho = Path(meta["state_file"])
        espelho = caminho.read_bytes()
        respostas = [json.dumps(dict(state="idle", turns=n)) for n in (7, 8)]
        self.herdr.state_files.clear()
        with patch.object(self.crew.remote(), "ssh", side_effect=respostas):
            self.assertEqual(self.tell()["state"], "idle")
        self.assertEqual(caminho.read_bytes(), espelho)
        self.assertEqual(self.herdr.sent[PAINEL], ["[chief] oi"])

    def test_remoto_gone_vence_espelho_ativo(self):
        self.remoto(state="working")
        self.crew.remote().ssh = lambda *args: '{"state":"gone"}'
        self.assertFalse(self.responder()["delivered"])
        self.assertFalse(self.herdr.sent)

    def test_colega_e_outra_pergunta_esperam_so_o_mesmo_painel(self):
        self.ask("segunda?")
        self.add_worker(name="t-livre", pane="w5:p1")
        fila = self.crew.module("crew_fila")
        tentar = fila.tentar_travar
        ocupado = threading.Event()
        soltar = threading.Event()
        bloqueios = set()
        dois = threading.Event()

        def observar(arquivo):
            conseguiu = tentar(arquivo)
            if not conseguiu:
                bloqueios.add(threading.get_ident())
                if len(bloqueios) == 2:
                    dois.set()
            return conseguiu

        def colar(step, *args):
            if args[-1] == SIM:
                ocupado.set()
                self.assertTrue(soltar.wait(10))
            return self.herdr.pane_send_text(step, *args)

        self.herdr.handlers["pane", "send-text"] = colar
        with patch.object(fila, "tentar_travar", observar), ThreadPoolExecutor(4) as pool:
            primeira = pool.submit(self.responder)
            try:
                self.assertTrue(ocupado.wait(5))
                colega = pool.submit(self.colega, "B", "t-job", "outro")
                segunda = pool.submit(self.responder, "nao", "P2")
                livre = pool.submit(self.colega, "B", "t-livre", "livre")
                livre.result(5)
                self.assertTrue(dois.wait(2), self.herdr.sent)
                self.assertNotIn(PAINEL, self.herdr.sent)
            finally:
                soltar.set()
            self.assertTrue(primeira.result()["delivered"])
            self.assertIn("fila", colega.result())
            self.assertIn("fila", segunda.result()["note"])
        self.assertEqual(self.herdr.sent[PAINEL][0], SIM)
        self.assertEqual(len(self.herdr.sent[PAINEL]), 3)

    def test_aviso_sem_conferencia_segura_o_painel_ate_o_estado_assentar(self):
        presa = []

        def colar_depois(segundos):
            if self.herdr.sent:
                marca = self.conversa.marca_do_painel(PAINEL)
                with open(marca + ".lock", "a+b") as trava:
                    presa.append((segundos, not self.crew.module("crew_fila").tentar_travar(trava)))

        with patch.object(self.crew.time, "sleep", colar_depois):
            self.crew.send("prompt", PAINEL, "aviso")
        self.assertEqual(presa, [(1, True)])
        self.assertFalse(Path(self.conversa.marca_do_painel(PAINEL)).exists())

    def test_painel_novo_com_o_mesmo_numero_nao_herda_o_marcador(self):
        marca = Path(self.conversa.marca_do_painel("w9:p1"))
        marca.write_bytes(b"")
        with self.assertRaisesRegex(self.crew.Fail, "pendente"):
            self.crew.send("prompt", "w9:p1", "oi")
        meta = self.crew.read_meta("t-job")
        self.assertEqual(self.crew.module("crew_retomada").abrir_painel(meta, "pi"), "w9:p1")
        self.assertFalse(marca.exists())
        self.crew.send("prompt", "w9:p1", "oi")
        self.assertEqual(self.herdr.sent["w9:p1"], ["oi"])

    def interromper(self, *args):
        raise KeyboardInterrupt

    def conferir_interrupcao(self, tecla):
        self.herdr.handlers["pane", tecla] = self.interromper
        with patch.object(self.crew.module("crew_uma_revisao"), "liberar") as solta:
            with self.assertRaisesRegex(self.crew.Fail, "marcador") as erro:
                self.tell()
        self.assertEqual(erro.exception.step, "confirmar")
        solta.assert_not_called()
        self.assertTrue(Path(self.conversa.marca_do_painel(PAINEL)).exists())

    def test_interrupcao_ao_colar_nao_libera_a_reserva(self):
        self.conferir_interrupcao("send-text")

    def test_interrupcao_no_enter_nao_libera_a_reserva(self):
        self.conferir_interrupcao("send-keys")

    def test_recado_barrado_pela_sobra_libera_a_reserva_de_revisao(self):
        Path(self.conversa.marca_do_painel(PAINEL)).write_bytes(b"")
        with patch.object(self.crew.module("crew_uma_revisao"), "liberar") as solta:
            with self.assertRaisesRegex(self.crew.Fail, "pendente"):
                self.tell()
        solta.assert_called_once()

    def test_resposta_interrompida_e_repetida_nao_volta_a_ficar_aberta(self):
        def morrer(*args):
            raise SystemExit

        with patch.dict(self.herdr.handlers, {("pane", "send-keys"): morrer}), self.assertRaises(SystemExit):
            self.responder()
        self.assertEqual(self.crew.decisions()["P1"]["entrega"], "indo")
        with self.assertRaisesRegex(self.crew.Fail, "pendente"):
            self.responder()
        p = self.crew.decisions()["P1"]
        self.assertEqual((p["status"], p["answer"], p["entrega"]), ("answered", "sim", "incerta"))
        self.assertEqual(self.herdr.typed[PAINEL], SIM)

    def test_estado_remoto_quebrado_vira_erro_claro_antes_de_colar(self):
        self.remoto()
        for texto in ("", "{", "[]", "{}"):
            with self.subTest(texto), patch.object(self.crew.remote(), "ssh", return_value=texto):
                with self.assertRaisesRegex(self.crew.Fail, "indisponível"):
                    self.tell()
        self.assertFalse(self.herdr.typed)

    def test_colagem_remota_sem_resposta_do_ssh_fica_incerta(self):
        painel = "@vps:time/w1:p2"
        self.herdr.panes[painel] = dict(alive=True, agent="pi")
        self.remoto(pane=painel)
        self.crew.remote().ssh = lambda *args: '{"state":"idle","turns":7}'

        def cair(*args):
            self.herdr.pane_send_text(*args)
            raise self.crew.Fail("ssh", "sem resposta")

        self.herdr.handlers["pane", "send-text"] = cair
        with self.assertRaisesRegex(self.crew.Fail, "sem resposta"):
            self.responder()
        self.assertEqual(self.crew.decisions()["P1"]["entrega"], "incerta")
        with self.assertRaisesRegex(self.crew.Fail, "pendente"):
            self.tell()
        self.assertEqual(self.herdr.typed[painel], SIM)
