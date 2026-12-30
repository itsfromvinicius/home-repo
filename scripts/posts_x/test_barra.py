import json
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from scripts.posts_x import barra, conferencia_robo, revisar
from scripts.posts_x.test_ultima_conferencia import ComBarra

NOTA = {"tipo": "nota", "evento": "e", "ponto": {"versao": "a@1"}, "texto": "one"}


class Leitura(ComBarra, unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.pasta = Path(temp.name)

    def preparar(self, pasta, nota):
        pasta.mkdir(exist_ok=True)
        notas = pasta / "notas.jsonl"
        (pasta / "barra.json").write_text(json.dumps({"notas": str(notas)}))
        notas.write_text(json.dumps(nota) + "\n")
        return notas

    def test_nao_le_linha_incompleta_e_desiste_no_limite_sem_girar(self):
        notas = self.preparar(self.pasta, NOTA)
        notas.write_text('{"tipo":')
        with self.escritor(""), patch.object(barra, "time") as relogio:
            instantes = iter((10, 10.01, 10.09, 10.1))

            def agora():
                instante = next(instantes, None)
                self.assertIsNotNone(instante, "a espera passou do limite")
                return instante

            relogio.monotonic.side_effect = agora
            with self.assertRaises(BlockingIOError), barra.conferir(self.pasta):
                self.fail("leitura durante a escrita")
            self.assertEqual(relogio.sleep.call_count, 2)
            for pausa in relogio.sleep.call_args_list:
                self.assertGreater(pausa.args[0], 0)
                self.assertLess(pausa.args[0], 0.01)

    def test_le_a_nota_inteira_quando_o_escritor_termina_durante_a_espera(self):
        with ExitStack() as recursos, patch.object(barra, "time") as relogio:
            recursos.enter_context(self.escritor(json.dumps(NOTA)))
            relogio.monotonic.side_effect = [20, 20.01, 20.11]
            relogio.sleep.side_effect = lambda _: recursos.close()
            try:
                with barra.conferir(self.pasta) as notas:
                    self.assertEqual(notas, [NOTA])
            except BlockingIOError:
                self.fail("a leitura desistiu antes de o escritor liberar na primeira pausa")
            relogio.sleep.assert_called_once()

    def test_a_leitura_aninhada_so_reaproveita_a_mesma_pasta(self):
        meio = self.pasta / "m"
        arquivo = self.preparar(meio, NOTA)
        with barra.conferir(meio):
            arquivo.unlink()
            for nome in ("a", "z"):
                outra = self.pasta / nome
                nova = NOTA | {"texto": nome}
                self.preparar(outra, nova)
                with barra.conferir(outra) as notas:
                    self.assertEqual(notas, [nova])
                with barra.conferir(meio) as notas:
                    self.assertEqual(notas, [NOTA])
        with barra.conferir(meio) as notas:
            self.assertEqual(notas, [])

    def test_evento_alvo_e_texto_sao_obrigatorios_e_tem_tipo(self):
        self.preparar(self.pasta, NOTA | {"evento": 7})
        with self.assertRaisesRegex(ValueError, "evento"), barra.conferir(self.pasta):
            self.fail("aceitou identificador numérico")
        for defeito in ([], 1, None):
            self.preparar(self.pasta, defeito)
            with self.assertRaisesRegex(ValueError, "evento"), barra.conferir(self.pasta):
                self.fail("aceitou registro sem campos")
        for chave, errado in (("evento", ""), ("ponto", []), ("texto", 1), ("tipo", "outro")):
            sem = NOTA.copy()
            del sem[chave]
            for nota in (sem, NOTA | {chave: errado}):
                self.preparar(self.pasta, nota)
                with self.subTest(nota=nota), self.assertRaises(ValueError), barra.conferir(self.pasta):
                    self.fail("aceitou nota inválida")

    def test_reabrir_nao_e_uma_nota_e_nao_exige_texto(self):
        self.preparar(self.pasta, {"tipo": "reabrir", "evento": "r"})
        self.assertEqual(conferencia_robo.anotacoes(self.pasta, "a", {"barra": revisar.SEM_NOTAS}), "")
        with barra.conferir(self.pasta) as notas:
            self.assertEqual(notas, [])
