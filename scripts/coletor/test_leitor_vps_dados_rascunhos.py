import json
import unittest
from datetime import timedelta

from scripts.aprender import modelo
from scripts.coletor import rascunhos_x, rotina_vps
from scripts.coletor.test_leitor_vps import AGORA, Aba, Base


class Rascunhos(Base):
    def guardar(self):
        def linha(chave, texto, horas, curtidas):
            secao, numero, autor = chave.split()
            data = (AGORA - timedelta(hours=horas)).isoformat()
            base = {
                "id": f"x-robo:{secao}:{numero}",
                "fonte": "x-robo",
                "secao": secao,
                "autor": autor,
                "texto": texto,
                "data": data,
            }
            return base | {
                "link": f"https://x.com/{autor}/status/{numero}",
                "numeros": {"curtidas": curtidas},
                "visto_em": data,
            }

        linhas = [linha("marcados 1 ana", "agentes rodando sozinhos", 2, 10), linha("marcados 2 ana", "bom dia", 30, 1)]
        linhas += [
            linha("marcados 3 ana", "outro dia qualquer", 40, 1),
            linha("marcados 4 bia", "meus agentes falharam", 5, 3),
        ]
        linhas += [
            linha("seguindo 5 caio", "agentes por todo lado", 3, 0),
            linha("marcados 6 duda", "assunto velho", 100, 99),
        ]
        linhas += [linha("bookmarks 7 eva", "como montar agentes", 10, 0)]
        (self.persona / "bruto").mkdir(exist_ok=True)
        (self.persona / "bruto/x-robo.jsonl").write_text(
            "".join(json.dumps(r) + "\n" for r in linhas), encoding="utf-8"
        )

    def linhas(self, *posts):
        linhas = []
        for chave, texto, horas in posts:
            secao, numero, autor = chave.split()
            data = (AGORA - timedelta(hours=horas)).isoformat()
            base = {
                "id": f"x-robo:{secao}:{numero}",
                "fonte": "x-robo",
                "secao": secao,
                "autor": autor,
                "texto": texto,
                "data": data,
            }
            linhas.append(base | {"link": f"https://x.com/{autor}/status/{numero}", "visto_em": data})
        (self.persona / "bruto").mkdir(exist_ok=True)
        (self.persona / "bruto/x-robo.jsonl").write_text(
            "".join(json.dumps(r) + "\n" for r in linhas), encoding="utf-8"
        )

    def responder(self, pedido):
        self.pedidos.append(pedido)
        posts = json.loads(pedido[pedido.index('{"voz"') :])["posts"]
        return json.dumps(
            {
                "rascunhos": [
                    {
                        "n": p["n"],
                        "reply": "quantos falharam?",
                        "quote": "o difícil é saber onde parou",
                        "ideia": "Onde travam?",
                    }
                    for p in posts
                ]
            }
        )

    def do_dia(self):
        return json.loads((self.persona / "robo-coleta/rascunhos/2026-12-27.json").read_text(encoding="utf-8"))

    def setUp(self):
        super().setUp()
        self.pedidos = []

    def test_so_post_das_ultimas_tres_horas_do_sininho_vira_rascunho_na_hora(self):
        posts = [("marcados 1 ana", "agentes rodando sozinhos", 1), ("marcados 2 bia", "receita de bolo", 1)]
        posts += [("marcados 3 caio", "agentes velhos", 4), ("seguindo 4 duda", "agentes por todo lado", 1)]
        self.linhas(*posts, ("bookmarks 5 eva", "como montar agentes", 10))
        self.assertEqual(rascunhos_x.rascunhar(self.persona, AGORA, self.responder), 2)
        [item, outro] = self.do_dia()["sininho"]
        self.assertEqual(outro["cruza"], [])
        self.assertEqual(
            (item["id"], item["reply"], item["cruza"], item["modelo"]),
            ("1", "quantos falharam?", ["agentes"], modelo.MODELO),
        )
        material = self.pedidos[0]
        self.assertTrue(all(fora not in material for fora in ("velhos", "por todo lado", "como montar")))
        ideia = self.jsonl("robo-coleta/ideias-do-sininho.jsonl")[0]
        self.assertEqual((ideia["id"], ideia["texto"]), ("1", "Onde travam?"))
        self.assertEqual((rascunhos_x.rascunhar(self.persona, AGORA, self.fail), len(self.pedidos)), (0, 1))
        self.assertEqual(
            rascunhos_x.medianas(self.persona / "robo-coleta"), ["do post ao rascunho: mediana 60 min em 2"]
        )

    def test_sem_teto_de_quantidade_o_texto_vai_inteiro_e_o_mais_novo_fica_em_cima(self):
        longo = "agentes " * 150 + "fim do texto"
        self.linhas(*[(f"marcados {n} p{n}", longo, (30 - n) / 20) for n in range(1, 26)])
        self.assertEqual(rascunhos_x.rascunhar(self.persona, AGORA, self.responder), 25)
        self.assertIn("fim do texto", self.pedidos[0])
        self.assertEqual(len(self.pedidos), 1)
        self.assertEqual([i["id"] for i in self.do_dia()["sininho"]][:2], ["25", "24"])
        ruins = {"n": 0, "reply": "veja https://x", "quote": "@ana isso", "ideia": "#tema"}
        self.assertEqual([rascunhos_x._texto(ruins, c) for c in ("reply", "quote", "ideia")], ["", "", ""])

    def test_post_ja_decidido_nao_volta_e_sem_post_novo_nao_chama_o_modelo(self):
        self.assertEqual(rascunhos_x.rascunhar(self.persona, AGORA, self.fail), 0)
        self.linhas(("marcados 1 ana", "agentes um", 1), ("marcados 2 bia", "agentes dois", 1))
        pasta = self.persona / "robo-coleta"
        (pasta / "rascunhos").mkdir(parents=True)
        (pasta / "retorno.jsonl").write_text('{"id": "1", "autor": "ana", "o_que": "usei"}\n', encoding="utf-8")
        a_mao = {"sininho": [{"id": "2", "reply": "ja foi", "quote": ""}], "tentados": []}
        (pasta / "rascunhos/2026-12-27.json").write_text(json.dumps(a_mao), encoding="utf-8")
        self.assertEqual(rascunhos_x.rascunhar(self.persona, AGORA, self.fail), 0)

    def test_nao_serve_depois_de_postei_nao_pesa_no_autor_a_menos_que_tenha_desfeito(self):
        toques = [("1", "postei"), ("1", "nao_serve"), ("2", "usei"), ("2", "usei"), ("2", "nao_serve")]
        toques += [("3", "postei"), ("3", "desfazer"), ("3", "nao_serve")]
        (self.persona / "robo-coleta").mkdir(exist_ok=True)
        (self.persona / "robo-coleta/retorno.jsonl").write_text(
            "".join(json.dumps({"id": i, "autor": "Ana", "o_que": o}) + "\n" for i, o in toques), encoding="utf-8"
        )
        self.assertEqual(rascunhos_x._notas(self.persona / "robo-coleta"), {"ana": 1})

    def test_o_cartao_diz_o_tipo_e_leva_o_titulo_do_artigo_e_o_post_citado(self):
        citado = {"autor": "@bia", "texto": "o post de cima"}
        self.assertEqual(rascunhos_x._cartao({"formato": "texto"}), {"tipo": "texto"})
        self.assertEqual(rascunhos_x._cartao({"formato": "imagem", "resposta": True}), {"tipo": "resposta"})
        self.assertEqual(
            rascunhos_x._cartao({"formato": "artigo", "titulo": "Um título"}),
            {"tipo": "artigo", "artigo": {"titulo": "Um título"}},
        )
        self.assertEqual(rascunhos_x._cartao({"formato": "citacao", "citado": citado})["citado"], citado)

    def test_recusa_do_modelo_fica_com_o_motivo_e_nao_vira_rascunho(self):
        self.linhas(("marcados 1 ana", "faltam 9h", 2))
        recusa = json.dumps({"rascunhos": [{"n": 0, "nao": "prazo já venceu"}]})
        self.assertEqual(rascunhos_x.rascunhar(self.persona, AGORA, lambda _: recusa), 0)
        self.assertEqual(self.do_dia()["recusados"], [{"id": "1", "motivo": "prazo já venceu"}])
        self.assertEqual(rascunhos_x.rascunhar(self.persona, AGORA, self.fail), 0)

    def test_teto_de_tokens_fica_escrito_para_a_tela_e_sai_quando_volta_a_rascunhar(self):
        self.linhas(("marcados 1 ana", "agentes um", 1))

        def estourar(_):
            raise modelo.Teto("teto")

        self.assertRaises(modelo.Teto, rascunhos_x.rascunhar, self.persona, AGORA, estourar)
        parado = self.do_dia()["parado"]
        self.assertEqual((parado["motivo"], parado["desde"]), ("teto", AGORA.isoformat()))
        self.assertEqual(rascunhos_x.rascunhar(self.persona, AGORA, self.responder), 1)
        self.assertNotIn("parado", self.do_dia())

    def test_nao_serve_tira_o_autor_e_o_mais_novo_fica_em_cima(self):
        self.linhas(
            ("marcados 1 ana", "agentes um", 1),
            ("marcados 2 bia", "agentes dois", 2.5),
            ("marcados 3 caio", "agentes três", 2),
            ("bookmarks 9 eva", "montar agentes", 10),
        )
        toques = [{"autor": "Ana", "o_que": "nao_serve", "id": str(n)} for n in (91, 92, 93)]
        toques += [{"autor": "bia", "o_que": "usei", "id": "94"}]
        (self.persona / "robo-coleta").mkdir(exist_ok=True)
        (self.persona / "robo-coleta/retorno.jsonl").write_text(
            "".join(json.dumps(t) + "\n" for t in toques) + "lixo\n", encoding="utf-8"
        )
        rascunhos_x.rascunhar(self.persona, AGORA, self.responder)
        self.assertEqual([i["autor"] for i in self.do_dia()["sininho"]], ["caio", "bia"])

    def test_de_madrugada_guarda_calado_e_as_oito_avisa_uma_vez_so_o_que_ainda_tem_menos_de_tres_horas(self):
        self.linhas(
            ("marcados 1 ana", "agentes um", 1),
            ("marcados 2 bia", "agentes dois", 2),
            ("bookmarks 9 eva", "montar agentes", 10),
        )
        madrugada = AGORA.replace(hour=9, minute=0)
        rascunhos_x.rascunhar(self.persona, madrugada, self.responder)
        self.assertEqual(rascunhos_x.avisar(self.persona, madrugada), 0)
        self.assertFalse((self.persona / "robo-coleta/aviso.json").exists())
        oito = AGORA.replace(hour=11, minute=0)
        self.assertEqual(
            (rascunhos_x.avisar(self.persona, oito), rascunhos_x.avisar(self.persona, oito + timedelta(minutes=10))),
            (1, 0),
        )
        aviso = json.loads((self.persona / "robo-coleta/aviso.json").read_text(encoding="utf-8"))
        self.assertEqual((sorted(aviso["ids"]), aviso["quando"]), (["1"], oito.isoformat()))
        self.assertEqual(rascunhos_x.avisar(self.persona, oito + timedelta(days=2)), 0)

    def test_resposta_quebrada_nao_repete_o_mesmo_post_e_falha_da_chamada_repete(self):
        self.linhas(("marcados 1 ana", "agentes um", 1), ("bookmarks 9 eva", "montar agentes", 10))

        def cair(_):
            raise OSError("teto")

        self.assertRaises(OSError, rascunhos_x.rascunhar, self.persona, AGORA, cair)
        self.assertRaises(ValueError, rascunhos_x.rascunhar, self.persona, AGORA, lambda _: "sem json")
        self.assertEqual(rascunhos_x.rascunhar(self.persona, AGORA, self.fail), 0)

    def test_sininho_rascunha_na_mesma_visita_sem_ferramentas_e_falha_do_modelo_nao_para(self):
        self.linhas(("marcados 1 ana", "agentes um", -2), ("bookmarks 9 eva", "montar agentes", 10))
        self.assertIn("--no-tools", modelo.comando(modelo.MODELO))
        self.modelo.side_effect = OSError("teto")
        self.agora = AGORA.replace(hour=13)
        self.reservar(AGORA + timedelta(days=2))
        self.assertEqual(rotina_vps.sininho(self.persona, self.mundo(Aba()), self.fail, lambda: 0.0), "ok")
        [medida] = [m for m in self.jsonl("robo-coleta/medidas.jsonl") if m["parte"] == "modelo"]
        self.assertEqual((medida["chamadas"], medida["tokens"]), (1, 0))
        self.assertFalse((self.persona / "robo-coleta/PARADO").exists())
        self.assertEqual(self.modelo.call_count, 1)


if __name__ == "__main__":
    unittest.main()
