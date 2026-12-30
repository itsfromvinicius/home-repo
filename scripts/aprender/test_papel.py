import contextlib
import io
import json
from unittest import mock

from scripts.aprender import caderno, modelo, papel
from scripts.aprender.amostra import Amostra
from scripts.video.escrita import avaliacao

PEDIDO = "FATOS: the oven runs 20 degrees cold"


def linha(post, decisao, texto, nota=""):
    base = dict(quando="2026-03-09T09:00:00+00:00", post=post, familia=post, decisao=decisao, versao=1)
    base |= dict(texto=texto, primeira_parte=texto, imagem=False)
    return base | {
        "notas": [{"alvo": "geral", "trecho": None, "comentario": nota}] if nota else [],
        "check": None,
        "no_ar": None,
        "visualizacoes": {},
    }


class ComCaderno(Amostra):
    def setUp(self):
        super().setUp()
        self.escrever(self.pasta / "posts/revisar/posts.json", {"posts": []})
        self.escrever(self.pasta / caderno.REGRAS, [{"id": "a", "estado": "pista", "diz": "Fale do forno dela"}])
        decisoes = [
            linha("pao", "aprovou", "Your bread lies"),
            linha("sal", "recusou", "Salt is a scam"),
            linha("mel", "recusou", "Honey is slow", "doce demais"),
        ]
        self.escrever(
            self.pasta / caderno.CADERNO, [*decisoes, linha("forno", "mudança", "The oven lied", "fale com ela")]
        )

    def montar(self, qual, **mais):
        return papel.montar(qual, self.pasta, papel.Pedido("forno", PEDIDO, **{"nota": "fale com ela"} | mais))


class Papel(ComCaderno):
    def test_post_da_ideia_usa_escritor_e_sinaliza_falha(self):
        with mock.patch.object(papel, "escrever", return_value="  Paper moon.\n") as escrever:
            self.assertEqual(modelo.escrever_post(self.pasta, "lua", PEDIDO), "Paper moon.")
            escrever.assert_called_once_with(self.pasta, papel.Pedido("lua", PEDIDO), esperar_cota=False)
            escrever.side_effect = papel.ErroDoPapel("ensaio")
            with self.assertRaises(modelo.Falha):
                modelo.escrever_post(self.pasta, "lua", PEDIDO)

    def test_escritor_da_linha_de_comando_espera_cota_por_padrao(self):
        with (
            mock.patch.object(papel.neon, "perguntar", side_effect=[papel.neon.SemCotaAgora(), "Moon"]) as chamar,
            mock.patch.object(papel, "_ate_a_cota", return_value=42),
            mock.patch.object(papel.time, "sleep") as esperar,
            contextlib.redirect_stderr(io.StringIO()),
        ):
            texto = papel.escrever(self.pasta, papel.Pedido("lua", PEDIDO), teste=False)
        self.assertEqual(texto, "Moon")
        esperar.assert_called_once_with(42)
        self.assertEqual(chamar.call_count, 2)

    def test_ideia_sem_cota_nao_espera_nem_repete(self):
        with (
            mock.patch.object(papel.neon, "perguntar", side_effect=[papel.neon.SemCotaAgora(), "extra"]) as chamar,
            mock.patch.object(papel.time, "sleep") as esperar,
            self.assertRaisesRegex(modelo.Falha, "Sem cota"),
        ):
            modelo.escrever_post(self.pasta, "lua", PEDIDO)
        esperar.assert_not_called()
        chamar.assert_called_once()

    def test_primeiro_post_e_fonte_sem_data(self):
        arquivo = self.pasta / "posts/revisar/posts.json"
        arquivo.unlink()
        with mock.patch.object(papel.neon, "perguntar", return_value="Moonlight") as chamar:
            with self.assertRaisesRegex(modelo.Falha, "data da fonte"):
                modelo.escrever_post(self.pasta, "lua", "FATOS: Veja https://example.invalid/lua")
            chamar.assert_not_called()
            self.assertEqual(modelo.escrever_post(self.pasta, "lua", PEDIDO), "Moonlight")
            self.assertEqual(json.loads(arquivo.read_text()), {"posts": []})
            existente = '{"posts": [], "extra": 1}'
            arquivo.write_text(existente)
            modelo.escrever_post(self.pasta, "sol", PEDIDO)
            self.assertEqual(arquivo.read_text(), existente)

    def test_o_escritor_recebe_regras_gosto_pedido_e_nota(self):
        recebido = self.montar("escritor")
        for parte in (
            "Fale do forno dela",
            "- Your bread lies",
            "- Honey is slow\n  motivo dele: doce demais",
            "- The oven lied\n  motivo dele: fale com ela",
            PEDIDO,
        ):
            self.assertIn(parte, recebido)
        self.assertNotIn("Salt is a scam", recebido)

    def test_mutante_so_a_ultima_versao_aprovada_de_cada_post_conta_e_a_nota_depois_derruba(self):
        velha, nova = linha("pao", "aprovou", "Your bread lies"), linha("pao", "aprovou", "Your loaf lies")
        self.assertNotIn("Your bread lies", papel.gosto([velha, nova]))
        boas, ruins = papel.gosto([nova, linha("pao", "mudança", "Your loaf lies", "asse de novo")]).split(
            "COM O MOTIVO"
        )
        self.assertNotIn("Your loaf lies", boas)
        self.assertIn("motivo dele: asse de novo", ruins)

    def test_mutante_o_revisor_nao_ve_o_rascunho_anterior_nem_o_da_mesma_familia(self):
        irmao = linha("forno-2", "mudança", "Ovens lie a lot", "corte a casca")
        with open(self.pasta / caderno.CADERNO, "a", encoding="utf-8") as arquivo:
            arquivo.write(json.dumps(irmao) + "\n")
        self.escrever(self.pasta / caderno.FAMILIAS, {"forno-2": "forno"})
        recebido = self.montar("revisor", texto="Your oven lies")
        self.assertIn("<TEXTO>\nYour oven lies\n</TEXTO>", recebido)
        self.assertIn("- Your bread lies", recebido)
        self.assertNotIn("The oven lied", recebido)
        self.assertNotIn("Ovens lie a lot", recebido)
        with self.assertRaises(papel.ErroDoPapel):
            self.montar("revisor", texto="Your oven lies", nota="antes era: The oven lied")

    def test_o_texto_e_so_do_revisor_e_o_revisor_nao_roda_sem_ele(self):
        for qual, texto in (("escritor", "Your oven lies"), ("revisor", "")):
            with self.subTest(qual), self.assertRaises(papel.ErroDoPapel):
                self.montar(qual, texto=texto)

    def rodar(self, resposta):
        for nome, corpo in (("pedido", PEDIDO), ("texto", "Your oven lies")):
            (self.videos / nome).write_text(corpo, encoding="utf-8")
        argumentos = [
            "revisor",
            "--post",
            "forno",
            "--pedido",
            str(self.videos / "pedido"),
            "--texto",
            str(self.videos / "texto"),
            "--pasta",
            str(self.pasta),
        ]
        saida = io.StringIO()
        with (
            mock.patch.object(papel.neon, "perguntar", return_value=resposta) as neon,
            contextlib.redirect_stdout(saida),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            codigo = papel.main(argumentos)
        return codigo, saida.getvalue(), neon.call_args.args[2]

    def test_mutante_sem_cota_espera_com_o_mesmo_modelo_e_monta_o_pedido_de_novo(self):
        falta, montados, avisos = papel.neon.SemCotaAgora("volta 20:04"), [], io.StringIO()
        with (
            mock.patch.object(papel.neon, "perguntar", side_effect=[falta, falta, "pronto"]) as neon,
            mock.patch.object(papel.time, "sleep") as dormir,
            contextlib.redirect_stderr(avisos),
        ):
            self.assertEqual(papel.perguntar("escritor", lambda: montados.append(1) or "pedido"), "pronto")
        self.assertEqual((dormir.call_count, len(montados)), (2, 3))
        self.assertEqual({chamada.args[0] for chamada in neon.call_args_list}, {papel.neon.MODELO})
        self.assertIn("esperando a cota, sem trocar de modelo. volta 20:04", avisos.getvalue())

    def test_a_espera_segue_a_conta_que_volta_primeiro_e_nunca_passa_de_dez_minutos(self):
        for voltas, esperado in (((1060, 5000), 60), ((9000, 5000), 600), ((0, 0), 600)):
            with (
                self.subTest(voltas),
                mock.patch.object(papel.agy_contas, "volta", side_effect=voltas),
                mock.patch.object(papel.time, "time", return_value=1000),
            ):
                self.assertEqual(papel._ate_a_cota(), esperado)

    def test_um_parecer_para_todas_as_dimensoes_da_versao(self):
        texto = "Your oven lies"
        entrada = dict(
            versao="2", formato="post", contexto=PEDIDO, regras="A", pecas=[dict(id="p", tipo="gancho", texto=texto)]
        )
        motivos = [dict(trecho=texto, porque="Teste", troca="Does it?", criterio=c) for c in ("voz", "gancho")]
        selo = avaliacao.chave(entrada)
        with mock.patch.object(
            papel.neon, "perguntar", return_value=json.dumps(dict(decisao="refaz", motivos=motivos))
        ) as pedir:
            resposta = papel.revisar(self.pasta, papel.Pedido("forno", PEDIDO, texto=texto))
            rel = avaliacao.relatorio(entrada | {"papel": json.loads(resposta) | {"chave": selo}})
            self.assertEqual(pedir.call_count, 1)
        self.assertEqual([a["criterio"] for a in rel["pecas"][0]["avaliacoes"]], ["voz", "gancho"])

    def test_a_revisao_sai_em_json_e_resposta_torta_nao_passa(self):
        codigo, saida, vaga = self.rodar('Ok: {"decisao": "refaz", "motivos": [], "rascunho": "x"}')
        self.assertEqual((codigo, json.loads(saida), vaga), (0, {"decisao": "refaz", "motivos": []}, "revisor"))
        for torta in ("sem json", '{"decisao": "talvez", "motivos": []}'):
            with self.subTest(torta):
                self.assertEqual(self.rodar(torta)[:2], (2, ""))
