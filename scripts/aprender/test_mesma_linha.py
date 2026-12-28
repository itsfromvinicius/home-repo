import contextlib
import io
import json
from unittest import mock

from scripts.aprender import mesma_linha, papel
from scripts.aprender.test_papel import PEDIDO, ComCaderno

V1 = "Your oven lies\nIt runs cold\nBuy a probe"
V2 = "Your oven fibs\nIt runs way cold\nBuy a probe"
TRES = ["The dial is off", "Heat never matches", "Trust no knob"]


def nota(versao, trecho, comentario="de novo", alvo="texto"):
    return {"versao": versao, "alvo": alvo, "trecho": trecho, "comentario": comentario}


class MesmaLinha(ComCaderno):
    def post(self, notas, textos=(V1, V2), **ultima):
        versoes = [{"n": n, "texto": texto, "imagem": ""} for n, texto in enumerate(textos, 1)]
        versoes[-1] |= ultima
        self.escrever(
            self.pasta / "posts/revisar/posts.json",
            {"posts": [{"id": "forno", "estado": "mudando", "versoes": versoes, "comentarios": notas}]},
        )

    def escrever_post(self, *respostas):
        self.avisos = io.StringIO()
        with (
            mock.patch.object(papel.neon, "perguntar", side_effect=respostas) as neon,
            contextlib.redirect_stderr(self.avisos),
        ):
            saida = papel.escrever(self.pasta, papel.Pedido("forno", PEDIDO))
        return saida, [c.args[1] for c in neon.call_args_list]

    def opcoes(self, lista=TRES):
        return json.dumps({"opcoes": lista})

    def test_segunda_nota_na_mesma_linha_pede_tres_opcoes_e_o_resto_fica_letra_por_letra(self):
        self.post([nota(1, "runs cold", "quero gancho"), nota(2, "It runs way cold", "continua fraquíssimo")])
        saida, (pedido,) = self.escrever_post(self.opcoes())
        for parte in (
            "três opções SÓ desta linha",
            "It runs way cold",
            "quero gancho",
            "continua fraquíssimo",
            V2,
            PEDIDO,
        ):
            self.assertIn(parte, pedido)
        self.assertEqual(
            json.loads(saida), {"versoes": [{"blocos": ["Your oven fibs", opcao, "Buy a probe"]} for opcao in TRES]}
        )

    def test_primeira_e_ultima_contam_pela_posicao_e_duas_linhas_vao_numa_chamada(self):
        self.post(
            [nota(1, "Your oven lies"), nota(1, "Buy a probe"), nota(2, "Your oven fibs"), nota(2, "Buy a probe")],
            (V1, "Your oven fibs\nIt runs cold\nAlso check\nBuy a probe"),
        )
        outras = ["Get a gauge", "Measure it yourself", "Spend five bucks"]
        saida, pedidos = self.escrever_post(json.dumps({"opcoes": [TRES, outras]}))
        self.assertEqual(len(pedidos), 1)
        self.assertEqual(
            [v["blocos"] for v in json.loads(saida)["versoes"]],
            [[a, "It runs cold", "Also check", b] for a, b in zip(TRES, outras, strict=True)],
        )

    def test_recusa_pede_de_novo_uma_vez_e_depois_e_erro(self):
        self.post([nota(1, "It runs cold"), nota(2, "It runs way cold")])
        tortas = {
            "duas": TRES[:2],
            "repetida": [TRES[0], TRES[0], TRES[1]],
            "parecidíssima": [TRES[0], TRES[0] + "f", TRES[1]],
            "já devolvida": ["it runs cold!", *TRES[:2]],
        }
        for nome, lista in tortas.items():
            with self.subTest(nome):
                saida, pedidos = self.escrever_post(self.opcoes(lista), self.opcoes())
                self.assertEqual((len(pedidos), len(json.loads(saida)["versoes"])), (2, 3))
                with self.assertRaises(mesma_linha.OpcoesTortas):
                    self.escrever_post(self.opcoes(lista), self.opcoes(lista))

    def test_vale_o_pedido_normal_quando_o_resto_tambem_precisa_mudar(self):
        repetiu = [nota(1, "It runs cold"), nota(2, "It runs way cold")]
        casos = {"outra linha": [*repetiu, nota(2, "Buy a probe")], "geral": [*repetiu, nota(2, None, alvo="geral")]}
        for nome, notas in casos.items():
            with self.subTest(nome):
                self.post(notas)
                saida, (pedido,) = self.escrever_post("normal")
                self.assertEqual(saida, "normal")
                self.assertNotIn("três opções", pedido)
                self.assertIn("vale o pedido normal", self.avisos.getvalue())
        self.post(repetiu, resposta={"texto": "Part two"})
        self.assertEqual(self.escrever_post("normal")[0], "normal")

    def test_uma_versao_so_ultima_sem_nota_ou_nota_de_imagem_nao_contam(self):
        casos = {
            "solitária": ([nota(2, "It runs way cold"), nota(2, "It runs way cold")], (V1, V2)),
            "última sem nota": ([nota(1, "It runs cold"), nota(2, "It runs way cold")], (V1, V2, V2)),
            "imagem": ([nota(1, "It runs cold", alvo="imagem"), nota(2, "It runs way cold")], (V1, V2)),
        }
        for nome, (notas, textos) in casos.items():
            with self.subTest(nome):
                self.post(notas, textos)
                self.assertEqual(self.escrever_post("normal")[0], "normal")
        self.post([nota(1, "It runs cold"), nota(2, "It runs way cold"), nota(2, "probe.png", alvo="imagem")])
        self.assertIn("versoes", self.escrever_post(self.opcoes())[0])


FORMATO_DO_TRIO = 'Responda com {"versoes":[{"blocos":["..."],"pt":["..."],"sentido":"..."}],"imagens":{}}'
BLOCOS = V2.split("\n")


def trio(linhas=TRES, imagens=None, **primeira):
    versoes = [
        {"blocos": [BLOCOS[0], nova, BLOCOS[2]], "pt": ["um", "dois", "tres"], "sentido": "o forno"} for nova in linhas
    ]
    versoes[0] |= primeira
    return json.dumps({"versoes": versoes, "imagens": {} if imagens is None else imagens})


class Trio(ComCaderno):
    post = MesmaLinha.post

    def setUp(self):
        super().setUp()
        self.post([nota(1, "runs cold", "quero gancho"), nota(2, "It runs way cold", "continua fraquíssimo")])
        self.fatos = f"{PEDIDO}\n{FORMATO_DO_TRIO}"

    def escrever_trio(self, *respostas):
        with (
            mock.patch.object(papel.neon, "perguntar", side_effect=respostas) as neon,
            contextlib.redirect_stderr(io.StringIO()),
        ):
            saida = papel.escrever(self.pasta, papel.Pedido("forno", self.fatos))
        return saida, [c.args[1] for c in neon.call_args_list]

    def test_uma_chamada_mantem_o_formato_inteiro_e_so_muda_a_linha_apontada(self):
        resposta = trio(imagens={"1": {"molde": "barras"}})
        saida, (pedido,) = self.escrever_trio(resposta)
        self.assertEqual(json.loads(saida), json.loads(resposta))
        for parte in (FORMATO_DO_TRIO, V2, "MUDE SÓ ESTA LINHA", "quero gancho", "continua fraquíssimo"):
            self.assertIn(parte, pedido)
        for fora in ("ignore o formato", '"opcoes"'):
            self.assertNotIn(fora, pedido)

    def test_resposta_fora_da_regra_pede_de_novo_uma_vez_e_depois_e_erro(self):
        tortas = {
            "branco sobrando": trio(blocos=[BLOCOS[0], TRES[0], BLOCOS[2] + " "]),
            "linha não apontada": trio(blocos=["Your oven lied", TRES[0], BLOCOS[2]]),
            "bloco a mais": trio(blocos=[*BLOCOS, "Now"]),
            "frase reciclada": trio(["It runs cold", *TRES[:2]]),
            "opção repetida": trio([TRES[0], TRES[0], TRES[1]]),
            "só um par": trio(TRES[:2]),
            "sem pt": trio(pt=["um"]),
            "sem sentido": trio(sentido=""),
            "sem imagens": trio().replace('"imagens"', '"outra"'),
        }
        for nome, torta in tortas.items():
            with self.subTest(nome):
                _, pedidos = self.escrever_trio(torta, trio())
                self.assertEqual(len(pedidos), 2)
                with self.assertRaises(mesma_linha.OpcoesTortas):
                    self.escrever_trio(torta, torta)

    def test_mostrar_imprime_o_pedido_que_o_escritor_recebe(self):
        _, (enviado,) = self.escrever_trio(trio())
        arquivo = self.pasta / "pedido.md"
        arquivo.write_text(self.fatos, encoding="utf-8")
        argumentos = ["escritor", "--post", "forno", "--pedido", str(arquivo), "--pasta", str(self.pasta), "--mostrar"]
        with mock.patch.object(papel.neon, "perguntar") as neon, contextlib.redirect_stdout(io.StringIO()) as tela:
            self.assertEqual(papel.main(argumentos), 0)
        neon.assert_not_called()
        self.assertEqual(tela.getvalue(), enviado + "\n")
