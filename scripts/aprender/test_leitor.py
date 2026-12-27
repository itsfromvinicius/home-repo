import json
from unittest import mock

from scripts.aprender import leitor, papel
from scripts.aprender.test_papel import PEDIDO, ComCaderno

TEXTO = "Zorb ran 40 loaves"
REVISAO = '{"decisao": "passa", "motivos": []}'


def leitura(sei=True, itens=None):
    itens = (
        itens
        if itens is not None
        else [
            {"trecho": "Zorb", "quer_dizer": "um nome", "sei": True},
            {"trecho": "40 loaves", "quer_dizer": "pães", "sei": sei},
        ]
    )
    return json.dumps({"itens": itens, "resumo": "pães"})


class Leitor(ComCaderno):
    def modo(self, qual):
        self.escrever(self.pasta / leitor.ARQUIVO, {"modo": qual})

    def revisar(self, *respostas):
        with mock.patch.object(papel.neon, "perguntar", side_effect=respostas) as neon:
            saida = json.loads(papel.revisar(self.pasta, papel.Pedido("forno", PEDIDO, "fale com ela", TEXTO)))
        return saida, [c.args[1] for c in neon.call_args_list]

    def anotado(self):
        arquivo = self.pasta / leitor.ANOTACOES
        return [json.loads(linha) for linha in arquivo.read_text().splitlines()] if arquivo.exists() else []

    def hoje(self):
        return self.montar("revisor", texto=TEXTO)

    def test_sem_o_arquivo_ou_desligado_o_pedido_ao_revisor_e_o_de_hoje(self):
        for preparar in (lambda: None, lambda: self.modo("desligado")):
            preparar()
            _, pedidos = self.revisar(REVISAO)
            self.assertEqual(pedidos, [self.hoje()])
        self.assertEqual(self.anotado(), [])

    def test_o_leitor_recebe_so_o_texto_e_com_tudo_sabido_segue_a_revisao_de_hoje(self):
        self.modo("barra")
        saida, (do_leitor, do_revisor) = self.revisar(leitura(), REVISAO)
        self.assertEqual((saida["decisao"], do_revisor), ("passa", self.hoje()))
        self.assertIn(TEXTO, do_leitor)
        for fora in (PEDIDO, "fale com ela", "Fale do forno dela", "Your bread lies"):
            self.assertNotIn(fora, do_leitor)

    def test_barra_devolve_refaz_sem_a_segunda_chamada(self):
        self.modo("barra")
        saida, pedidos = self.revisar(leitura(sei=False))
        self.assertEqual(
            (saida["decisao"], [m["trecho"] for m in saida["motivos"]], len(pedidos)), ("refaz", ["40 loaves"], 1)
        )

    def test_anota_grava_e_nao_muda_a_decisao(self):
        self.modo("anota")
        saida, pedidos = self.revisar(leitura(sei=False), REVISAO)
        self.assertEqual((saida["decisao"], len(pedidos), self.anotado()[0]["itens"][1]["sei"]), ("passa", 2, False))
        saida, pedidos = self.revisar("torto", "torto", REVISAO)
        self.assertEqual((saida["decisao"], len(pedidos), "erro" in self.anotado()[1]), ("passa", 3, True))

    def test_resposta_torta_pede_de_novo_uma_vez_e_depois_e_erro(self):
        self.modo("barra")
        um = {"trecho": "Zorb", "quer_dizer": "um nome", "sei": True}
        tortas = {
            "número pulado": [um],
            "trecho inventado": [
                um,
                {"trecho": "41 loaves", "quer_dizer": "pães 40", "sei": True},
                {"trecho": "40", "quer_dizer": "n", "sei": True},
            ],
            "significado vazio": [um, {"trecho": "40", "quer_dizer": " ", "sei": True}],
            "sei que não é sim ou não": [um, {"trecho": "40", "quer_dizer": "n", "sei": "talvez"}],
        }
        for nome, itens in tortas.items():
            with self.subTest(nome):
                saida, pedidos = self.revisar(leitura(itens=itens), leitura(), REVISAO)
                self.assertEqual((saida["decisao"], len(pedidos)), ("passa", 3))
                with self.assertRaises(papel.ErroDoPapel):
                    self.revisar(leitura(itens=itens), leitura(itens=itens))

    def test_sem_numero_no_texto_ainda_exige_lista_e_resumo(self):
        for torta in (
            '{"itens": {}, "resumo": "x"}',
            '{"itens": []}',
            '{"itens": [], "resumo": " "}',
            '{"itens": [], "resumo": 1}',
        ):
            with self.subTest(torta), self.assertRaises(leitor.LeituraTorta):
                leitor.conferir(torta, "Zorb did it")
        self.assertEqual(leitor.conferir('{"itens": [], "resumo": "x"}', "Zorb did it"), [])

    def test_modo_desconhecido_nao_passa_calado(self):
        self.modo("barrar")
        with self.assertRaises(leitor.LeituraTorta):
            self.revisar(REVISAO)

    def test_texto_que_o_revisor_nao_pode_julgar_nao_gasta_o_leitor(self):
        self.modo("barra")
        with mock.patch.object(papel.neon, "perguntar") as neon, self.assertRaises(papel.ErroDoPapel):
            papel.revisar(self.pasta, papel.Pedido("forno", PEDIDO, "antes: The oven lied", TEXTO))
        neon.assert_not_called()
