import os
import unittest
from unittest import mock

from scripts.test_crew import minutes_ago
from scripts.test_crew_espera import Fila


class EntreDuasRodadas(Fila):
    def test_avise_vivo_nao_soa_parado_ate_vencer(self):
        meta = self.ocioso()
        self.avise(meta, limite=60)
        with mock.patch.object(self.crew, "has_own_commit", return_value=False):
            self.watch()
            self.assertFalse(self.parado(meta))
            self.assertEqual(self.tipos("stalled"), [])
            self.avise(meta, minutos=61, limite=60)
            self.watch()
        self.assertTrue(self.parado(meta))
        self.assertEqual(len(self.tipos("stalled")), 1)

    def test_o_prazo_do_avise_inclui_o_ultimo_minuto(self):
        meta = self.ocioso()
        self.avise(meta, limite=60)
        for minutos, parado in ((60, False), (60.1, True)):
            with self.subTest(minutos), mock.patch.object(self.crew, "minutes_since", return_value=minutos):
                self.assertEqual(self.parado(meta), parado)

    def test_limite_alto_nao_cala_comando_pendurado_alem_do_limite_padrao(self):
        meta = self.ocioso()
        self.avise(meta, limite=10000)
        for minutos, parado in ((90, False), (90.1, True), (9000, True)):
            with self.subTest(minutos), mock.patch.object(self.crew, "minutes_since", return_value=minutos):
                self.assertEqual(self.parado(meta), parado)

    def test_limite_alto_nao_segura_o_relatorio_antigo_alem_do_limite_padrao(self):
        meta = self.ocioso()
        with open(meta["report"], "w") as f:
            f.write("pronto")
        os.utime(meta["report"], (self.agora - 10000 * 60,) * 2)
        self.crew.emit("told", meta["name"], message="refaça")
        espera = self.crew.module("crew_espera")
        for minutos, antigo in ((90, False), (9000, True)):
            self.avise(meta, limite=10000)
            with self.subTest(minutos), mock.patch.object(self.crew, "minutes_since", return_value=minutos):
                self.assertEqual(espera.relatorio_antigo(meta), antigo)

    def test_rodada_na_fila_sob_avise_longo_continua_esperando(self):
        meta = self.ocioso()
        self.avise(meta, minutos=200, limite=10000)
        self.ficha()
        self.assertFalse(self.parado(meta))

    def test_a_ficha_de_outro_worker_na_fila_nao_tira_a_folga(self):
        meta = self.ocioso()
        self.avise(meta)
        for outro in ("a-outro", "t-outro"):
            self.ficha(worker=outro)
            with self.subTest(outro):
                self.assertFalse(self.parado(meta))

    def test_a_mesa_mostra_quem_espera_o_avise_como_rodando(self):
        meta = self.ocioso()
        self.avise(meta)
        with mock.patch.object(self.crew, "has_own_commit", return_value=False):
            snap = self.crew.snapshot(meta, False, 20)
        mesa = self.crew.module("crew_mesa_texto")
        self.assertEqual(mesa.grupo_de(meta, snap, []), "running")
        grupos = dict(running=[dict(meta, _snap=snap)], review=[], trouble=[])
        self.assertIn("parado, esperando o avise", "\n".join(mesa.linhas_dos_workers(grupos)))

    def test_decisao_aberta_vem_antes_do_avise_na_mesa(self):
        meta = self.ocioso()
        self.avise(meta)
        mesa = self.crew.module("crew_mesa_texto")
        for worker, status, espera in (
            ("t-job", "open", "a sua decisão"),
            ("t-job", "answered", "o avise"),
            ("t-outro", "open", "o avise"),
        ):
            with self.subTest(worker=worker, status=status):
                self.crew.log_decision(dict(id="d1", worker=worker, status=status, answered_at=minutes_ago(41)))
                with mock.patch.object(self.crew, "has_own_commit", return_value=False):
                    snap = self.crew.snapshot(meta, False, 20)
                abertas = [d for d in self.crew.decisions().values() if d["status"] == "open"]
                self.assertEqual(mesa.grupo_de(meta, snap, abertas), "running")
                grupos = dict(running=[dict(meta, _snap=snap)], review=[], trouble=[])
                self.assertIn("parado, esperando " + espera, "\n".join(mesa.linhas_dos_workers(grupos)))

    def test_avise_que_nao_vale_continua_parado(self):
        meta = self.ocioso()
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

    def test_erro_outro_agente_ou_outra_maquina_nao_ganham_a_folga(self):
        meta = self.ocioso()
        self.avise(meta)
        espera = self.crew.module("crew_espera")
        veredito = dict(stalled=True)
        limpo = dict(cause=None, not_pi=False)
        for outro, snap in (
            (meta, dict(limpo, cause="erro do provedor")),
            (meta, dict(limpo, not_pi=True)),
            (dict(meta, host="vps"), limpo),
            (dict(meta, error=dict(error="x")), limpo),
        ):
            with self.subTest(snap=snap, meta=outro):
                self.assertEqual(espera.com_o_avise(outro, snap, veredito), veredito)


if __name__ == "__main__":
    unittest.main()
