import shutil
import subprocess
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("node"), "precisa do node")
class ResponderSemNavegador(unittest.TestCase):
    def provar(self, arquivo):
        prova = Path(__file__).with_name("telas") / arquivo
        feito = subprocess.run(["node", "--test", str(prova)], capture_output=True, text=True, timeout=60)
        self.assertEqual(feito.returncode, 0, feito.stdout + feito.stderr)

    def test_fila_e_idades_no_modulo_servido(self):
        self.provar("responder.test.cjs")

    def test_o_rascunho_a_vista_e_o_aberto_no_x_e_nunca_some(self):
        self.provar("responder-tipo.test.cjs")

    def test_reler_repoe_a_tela_na_altura_em_que_estava(self):
        self.provar("responder-paginas.test.cjs")

    def test_desfazer_sem_leitura_nao_puxa_o_dono_depois(self):
        self.provar("responder-desfazer.test.cjs")
