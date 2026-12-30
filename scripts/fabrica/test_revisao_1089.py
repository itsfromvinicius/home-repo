import unittest
from scripts.fabrica import fila, test_admissao as apoio


class Revisao1089(unittest.TestCase):
    setUp = apoio.Admissao.setUp
    escrever = apoio.Admissao.escrever
    promover = apoio.Admissao.promover
    execucao = apoio.Admissao.execucao

    def interromper_escrita(self, metodo, marca):
        def api(verbo, rota, dados=None):
            if verbo == metodo and (rota.endswith("/" + marca) or marca in (dados or {}).get("labels", [])):
                raise TimeoutError(rota)
            self.escrever(verbo, rota, dados)

        self.escrita.pedir.side_effect = api
        with self.assertRaises(TimeoutError):
            self.promover()
        self.escrita.pedir.side_effect = self.escrever

    def test_promocao_normal_interrompida_nao_gastou_reposicao(self):
        self.marcas = {fila.ESPERA}
        self.interromper_escrita("DELETE", fila.ESPERA)
        self.assertEqual(self.inicios, [7])
        self.promover()
        self.assertEqual((self.inicios, self.marcas), ([7, 7], {fila.IMPLEMENTAR, fila.ESPERA}))

    def test_post_de_reposicao_interrompido_nao_zera_contagem(self):
        self.interromper_escrita("POST", fila.IMPLEMENTAR)
        self.assertEqual(self.marcas, {fila.ESPERA})
        self.promover()
        self.assertEqual(self.inicios, [7])
        self.promover()
        self.assertEqual((self.inicios, self.marcas), ([7], {"agent:blocked"}))

    def test_retomada_de_reposicao_respeita_execucao_pendente(self):
        self.interromper_escrita("POST", fila.IMPLEMENTAR)
        self.execucao("pending")
        self.promover()
        self.assertEqual(self.inicios, [])

    def test_pedido_parado_nao_consome_a_ultima_vaga(self):
        for marca in ("agent:blocked", "needs-a-human"):
            with self.subTest(marca=marca):
                pedidos = [
                    fila.Pedido(7, "01", frozenset({fila.ESPERA, marca})),
                    fila.Pedido(8, "02", frozenset({fila.ESPERA})),
                ]
                self.assertEqual(fila.livres(self.cliente, pedidos, fila.vagas(2, 0, 0)), {8})


if __name__ == "__main__":
    unittest.main()
