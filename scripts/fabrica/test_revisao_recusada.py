import unittest

from scripts.fabrica import test_revisar


class Recusada(test_revisar.Base):
    def test_primeira_revisao_recusada_ou_pulada_nao_conta(self):
        self.assertEqual(self.rodar("liberar")[1]["recusada"], "")
        aberto, feita = self.github.trabalhos
        recusado, pulada = {**aberto, "conclusion": "failure"}, {**feita, "conclusion": "skipped"}
        casos = [
            (
                "failure",
                [recusado, pulada],
                ["Recusado: o teto de 20 execuções por dia acabou.", "Process completed with exit code 1."],
                "o teto de 20 execuções por dia acabou",
            ),
            (
                "failure",
                [recusado, pulada],
                ["Recusado: quem pôs a etiqueta não tem escrita no repositório."],
                "quem pôs a etiqueta não tem escrita no repositório",
            ),
            ("failure", [recusado, pulada], ["Recusado: a Fábrica está desligada."], "a Fábrica está desligada"),
            *(
                (fim, trabalhos, [], "a primeira revisão não rodou até o fim")
                for fim, trabalhos in (
                    ("success", [aberto, pulada]),
                    ("success", [aberto]),
                    ("success", []),
                    ("failure", [aberto, feita]),
                )
            ),
        ]
        for fim, trabalhos, avisos, motivo in casos:
            with self.subTest(fim=fim, trabalhos=trabalhos, avisos=avisos):
                self.corrida, self.github.trabalhos, self.github.avisos = (
                    {**test_revisar.CORRIDA, "conclusion": fim},
                    trabalhos,
                    avisos,
                )
                self.assertEqual(self.rodar("liberar")[1]["recusada"], motivo)

    def test_a_recusada_diz_o_motivo_num_comentario_so_sai_da_fila_e_recomeca(self):
        self.github.rotulos = ["fabrica:na-fila-esperando-checks", "bug"]
        for motivo in ("o teto acabou", "quem pediu não tem escrita"):
            self.rodar("parar", RECUSADA=motivo)
            self.assertEqual(len(self.github.comentarios), 1)
            self.assertTrue(self.github.comentarios[0]["body"].startswith(f"Não revisada: {motivo}."))
        self.assertEqual(sorted(self.github.rotulos), ["bug", "fabrica:parada"])
        self.assertEqual(({um[1] for um in self.github.portas}, self.github.consertos), ({"failure"}, []))
        self.assertEqual(self.tudo(), ["fabrica:na-fila-esperando-checks"])


if __name__ == "__main__":
    unittest.main()
