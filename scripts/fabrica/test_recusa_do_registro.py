import unittest

from scripts.fabrica import diagnostico as d
from scripts.fabrica import registro_do_revisor as alvo
from scripts.fabrica.test_diagnostico import diagnosticar

BASE = "o registrador não aceitou os achados deste parecer"
ACHADO = dict(path="scripts/x.py", line=1, title="corta", repetition=1, danger=1, proof="rodei", security=False)


def dito(saida, *achados):
    return str(alvo.recusa(BASE, {"findings": list(achados)}, saida))


class Motivo(unittest.TestCase):
    def test_leva_a_linha_sem_o_trecho_citado(self):
        saida = 'Veredito: x\n✗ Nada foi publicado na PR 12: achado fora da lista: "texto "citado" aqui" (ponha)'
        esperado = f'{BASE}: ✗ Nada foi publicado na PR 12: achado fora da lista: "…" (ponha)'
        self.assertEqual(esperado, dito(saida, ACHADO))

    def test_seguranca_nao_aparece(self):
        linha = "✗ o achado scripts/x.py baixou"
        for saida, achado in ((linha, ACHADO | {"security": True}), ("✗ o token vaza", ACHADO)):
            with self.subTest(saida=saida):
                self.assertEqual(f"{BASE}: ✗ motivo reservado", dito(saida, achado))

    def test_sem_linha_fica_o_motivo_de_antes(self):
        self.assertEqual(BASE, dito("nada", ACHADO | {"security": True}))

    def test_o_diagnostico_reconhece_a_recusa(self):
        achado = diagnosticar(f"##[error]{BASE}: ✗ x")
        self.assertEqual((d.DEFEITO, "registro-recusado"), achado)


if __name__ == "__main__":
    unittest.main()
