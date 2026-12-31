import os
import re
import signal
import time
import unittest
from pathlib import Path
from unittest import mock

from scripts import agy_contas
from scripts.coletor import guarda, prazo_x, rascunhos_x, rotina_vps
from scripts.coletor.test_leitor_vps import AGORA, Aba
from scripts.coletor.test_lote_x import RESPOSTAS, ComPost
from scripts.video.escrita import neon

MINUTO = 60


class RelogioFalso:
    def __init__(self):
        self.agora, self.toca_em = 1000.0, None

    def __call__(self):
        return self.agora

    def armar(self, _, segundos):
        self.toca_em = self.agora + segundos if segundos else None

    def andar(self, segundos):
        if self.toca_em is not None and self.agora + segundos >= self.toca_em:
            self.agora = self.toca_em
            signal.raise_signal(signal.SIGALRM)
        self.agora += segundos


class Prazo(ComPost):
    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.object(agy_contas, "espera", return_value=None))

    def visitar(self, leitura=0, fila=0, **demora):
        relogio, chamadas = RelogioFalso(), []

        def ler(*_):
            relogio.andar(leitura * MINUTO)
            return True

        def perguntar(_modelo, _pedido, papel, vez=(None, lambda: None)):
            relogio.andar(fila * MINUTO)
            vez[1]()
            chamadas.append(papel)
            relogio.andar(demora.get(papel, 1) * MINUTO)
            return RESPOSTAS[papel]

        with (
            mock.patch.object(signal, "setitimer", relogio.armar),
            mock.patch.object(neon, "perguntar", perguntar),
            mock.patch.object(rotina_vps, "_ler_parte", ler),
        ):
            self.assertEqual(rotina_vps.sininho(self.persona, self.mundo(Aba()), self.fail, relogio), "ok")
        self.assertIsNone(relogio.toca_em)
        with guarda.tranca(self.coleta, esperar=False):
            pass
        return chamadas, (relogio.agora - 1000) / MINUTO

    def ultimo_resultado(self):
        return self.jsonl("robo-coleta/medidas.jsonl")[-1]["resultado"]

    def test_leitura_e_duas_fases_lentas_acabam_antes_do_servico(self):
        servico = (Path(rotina_vps.__file__).parent / "sininho-vps.service").read_text(encoding="utf-8")
        do_servico = int(re.search(r"TimeoutStartSec=(\d+)min", servico)[1])
        self.assertEqual(do_servico, 20)
        _, minutos = self.visitar(leitura=4, escritor=10, revisor=20)
        self.assertEqual(minutos, 17)

    def test_revisor_cortado_deixa_a_escrita_pronta_para_a_visita_seguinte(self):
        self.assertEqual(self.visitar(escritor=10, revisor=20)[0], ["escritor", "revisor"])
        self.assertEqual((self.cartoes(), self.ultimo_resultado()), ([], "adiado: modelo (RevisaoAdiada)"))
        self.assertEqual(self.visitar()[0], ["revisor"])
        self.assertEqual(self.cartoes(), ["I kept the old count"])

    def test_revisor_sempre_cortado_para_na_segunda(self):
        chamadas = [self.visitar(revisor=20)[0] for _ in range(4)]
        self.assertEqual(chamadas, [["escritor", "revisor"], ["revisor"], [], []])

    def test_escritor_cortado_no_meio_gasta_a_tentativa(self):
        self.assertEqual([self.visitar(escritor=20)[0] for _ in range(2)], [["escritor"], []])
        self.assertEqual(self.cartoes(), [])

    def test_cortado_na_fila_nao_gasta_a_tentativa(self):
        self.assertEqual(self.visitar(fila=30), ([], 17))
        self.assertEqual(self.ultimo_resultado(), "adiado: modelo (SemTempo)")
        self.assertEqual(self.visitar()[0], ["escritor", "revisor"])
        self.assertEqual(self.cartoes(), ["I kept the old count"])

    def test_nao_comeca_chamada_com_menos_de_um_minuto(self):
        self.assertEqual(self.visitar(leitura=16.5)[0], [])
        self.assertEqual(self.visitar(leitura=16)[0], ["escritor"])

    def test_o_corte_de_verdade_sai_da_fila_e_mata_o_neon(self):
        casa = self.persona / "casa"
        (casa / "bin").mkdir(parents=True)
        agy = casa / "bin/agy"
        agy.write_text(f"#!/bin/sh\necho $$ > {casa}/pid\nexec sleep 30\n", encoding="utf-8")
        agy.chmod(0o755)
        ambiente = {"AGY_HOME": str(casa), "NEON_VAGAS": str(casa / "vagas")}
        with mock.patch.dict(os.environ, ambiente), mock.patch("scripts.coletor.prazo_x.MINIMO_S", 0):
            inicio = time.monotonic()
            with guarda.tranca(casa / "vagas/escritor"), self.assertRaisesRegex(Exception, "tempo da rotina"):
                rascunhos_x.rascunhar(self.persona, AGORA, resta=lambda: 0.3)
            self.assertFalse((casa / "pid").exists())
            with self.assertRaisesRegex(Exception, "no meio da chamada"):
                rascunhos_x.rascunhar(self.persona, AGORA, resta=lambda: 1)
            self.assertLess(time.monotonic() - inicio, 10)
        self.assertRaises(ProcessLookupError, os.kill, int((casa / "pid").read_text()), 0)
        self.assertEqual(signal.getitimer(signal.ITIMER_REAL)[0], 0)
        self.assertIs(signal.getsignal(signal.SIGALRM), signal.SIG_DFL)


class Chamar(unittest.TestCase):
    def test_precisa_de_um_minuto_inteiro_para_chamar(self):
        self.assertEqual(prazo_x.chamar(lambda: 60, lambda _: "resposta"), "resposta")
        with self.assertRaises(prazo_x.SemTempo):
            prazo_x.chamar(lambda: 59.9, self.fail)

    def test_so_o_corte_depois_de_comecar_vira_interrompida(self):
        def cortada(comecar, comeca):
            if comeca:
                comecar()
            signal.raise_signal(signal.SIGALRM)

        for comeca, esperado in (
            (True, prazo_x.Interrompida),
            (False, prazo_x.SemTempo),
        ):
            with self.subTest(comeca=comeca), self.assertRaises(esperado):
                prazo_x.chamar(lambda: 60, lambda comecar, comeca=comeca: cortada(comecar, comeca))
