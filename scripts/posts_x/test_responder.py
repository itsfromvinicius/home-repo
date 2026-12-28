import json
import threading
from unittest import mock
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import timedelta
from pathlib import Path

from scripts.posts_x import app, mao, marcar, responder, revisar
from scripts.posts_x.test_app import Base

COISA = '<img src=x onerror="window.furo = 1"> & "aspas"'


class ComRascunhos(Base):
    def item(self, numero, horas, **mais):
        momento = marcar.agora_no_fuso(self.pasta) - timedelta(hours=horas)
        link = f"https://x.com/exemplo_ana/status/{numero}"
        cru = {
            "id": numero,
            "link": link,
            "autor": "exemplo_ana",
            "texto": "Dois agentes travaram.",
            "publicado_em": momento.isoformat(),
        }
        return cru | {"reply": "No mesmo passo?", "quote": "Saber onde parou é o difícil."} | mais

    def escrever(self, *itens, dias=0):
        dia = marcar.agora_no_fuso(self.pasta) - timedelta(days=dias)
        arquivo = self.pasta.parent / responder.PASTA / "rascunhos" / f"{dia:%Y-%m-%d}.json"
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_text(json.dumps({"sininho": list(itens), "tentados": []}), encoding="utf-8")

    def escrever_responderam(self, *itens):
        pasta = self.pasta.parent / responder.PASTA
        pasta.mkdir(exist_ok=True)
        (pasta / responder.RESPONDERAM).write_text(json.dumps(itens), encoding="utf-8")

    def recebido(self, numero, **mais):
        acima = {"autor": "exemplo_caio", "texto": "Usei uma forma menor."}
        return self.item(numero, 26, acima=acima, respondido=False) | mais

    def ids(self):
        return [item["id"] for item in responder.dados(self.pasta)["itens"]]

    def anotado(self):
        arquivo = self.pasta.parent / responder.PASTA / "retorno.jsonl"
        return [json.loads(linha) for linha in arquivo.read_text(encoding="utf-8").splitlines()]


class Lista(ComRascunhos):
    def test_le_hoje_e_ontem_o_mais_novo_primeiro_e_so_de_24_horas(self):
        self.escrever(self.item("1", 23), self.item("3", 25), dias=1)
        self.escrever(self.item("2", 1))
        self.assertEqual(self.ids(), ["2", "1"])

    def test_sem_arquivo_fica_vazia_e_arquivo_estragado_avisa(self):
        self.assertEqual(responder.dados(self.pasta), {"itens": [], "falha": False, "aviso": None})
        self.escrever(self.item("1", 1))
        arquivo = next((self.pasta.parent / responder.PASTA / "rascunhos").iterdir())
        arquivo.write_text("{", encoding="utf-8")
        self.assertEqual(responder.dados(self.pasta), {"itens": [], "falha": True, "aviso": None})

    def test_item_torto_ou_com_link_de_fora_nao_aparece(self):
        tortos = [self.item("1", 1, link="javascript:alert(1)"), self.item("2", 1, link="https://x.com/a/status/9")]
        tortos += [self.item("3", 1, publicado_em="ontem"), self.item("4", 1, reply="", quote=""), "solto"]
        self.escrever(*tortos, self.item("5", 1, quote=""))
        [item] = responder.dados(self.pasta)["itens"]
        self.assertEqual((item["id"], list(item["rascunhos"])), ("5", ["reply"]))

    def test_abrir_guarda_o_texto_e_so_postei_ou_nao_serve_tiram(self):
        self.escrever(self.item("1", 1), self.item("2", 2))
        responder.registrar(self.pasta, {"id": "1", "o_que": "usei", "tipo": "reply", "texto": "Mudei o texto."})
        aberto = responder.dados(self.pasta)["itens"][0]
        self.assertEqual((aberto["rascunhos"]["reply"], aberto["abertos"]), ("Mudei o texto.", ["reply"]))
        with self.assertRaises(revisar.Recusa):
            responder.registrar(self.pasta, {"id": "1", "o_que": "postei", "tipo": "quote"})
        responder.registrar(self.pasta, {"id": "1", "o_que": "postei", "tipo": "reply"})
        self.assertEqual(self.ids(), ["2"])
        with self.assertRaises(revisar.Recusa):
            responder.registrar(self.pasta, {"id": "1", "o_que": "nao_serve"})
        responder.registrar(self.pasta, {"id": "1", "o_que": "desfazer"})
        self.assertEqual(self.ids(), ["1", "2"])
        with self.assertRaises(revisar.Recusa):
            responder.registrar(self.pasta, {"id": "1", "o_que": "desfazer"})
        responder.registrar(self.pasta, {"id": "2", "o_que": "nao_serve"})
        self.assertEqual(self.ids(), ["1"])
        with self.assertRaises(revisar.Recusa):
            responder.registrar(self.pasta, {"id": "2", "o_que": "desfazer"})
        um, *_, dois = self.anotado()
        self.assertEqual(
            (um["autor"], um["o_que"], um["tipo"], um["texto"]), ("exemplo_ana", "usei", "reply", "Mudei o texto.")
        )
        self.assertEqual(set(dois), {"id", "autor", "o_que", "quando"})

    def test_toques_sobrepostos_no_mesmo_cartao_so_um_decide(self):
        self.escrever(self.item("1", 1), self.item("2", 2))
        responder.registrar(self.pasta, {"id": "1", "o_que": "usei", "tipo": "reply", "texto": "Oi."})
        anotar, chegaram, solta = responder._anotar, threading.Event(), threading.Event()

        def devagar(pasta, linha):
            if linha["o_que"] == "postei":
                chegaram.set()
                solta.wait(5)
            return anotar(pasta, linha)

        with mock.patch.object(responder, "_anotar", devagar), ThreadPoolExecutor(2) as juntos:
            postei = juntos.submit(responder.registrar, self.pasta, {"id": "1", "o_que": "postei", "tipo": "reply"})
            self.assertTrue(chegaram.wait(5))
            nao = juntos.submit(responder.registrar, self.pasta, {"id": "1", "o_que": "nao_serve"})
            self.assertEqual(wait([nao], 0.3).done, set())
            solta.set()
            postei.result(5)
            with self.assertRaises(revisar.Recusa):
                nao.result(5)
        responder.registrar(self.pasta, {"id": "2", "o_que": "nao_serve"})
        self.assertEqual([linha["o_que"] for linha in self.anotado()], ["usei", "postei", "nao_serve"])

    def test_o_post_vai_completo_e_so_com_imagem_guardada_aqui(self):
        citado = {
            "autor": "exemplo_bia",
            "nome": "Bia",
            "texto": "Antes.\nDepois.",
            "imagens": ["https://pbs.twimg.com/a.jpg", "../../x.jpg"],
        }
        self.escrever(
            self.item(
                "1", 1, nome="Ana", foto="0123456789ab.jpg", citado=citado, acima="torto", resposta_a="exemplo_caio"
            )
        )
        [item] = responder.dados(self.pasta)["itens"]
        self.assertEqual(
            (item["nome"], item["foto"], item["resposta_a"], item["acima"]),
            ("Ana", "0123456789ab.jpg", "exemplo_caio", None),
        )
        self.assertEqual((item["citado"]["texto"], item["citado"]["imagens"]), ("Antes.\nDepois.", []))
        pasta = self.pasta.parent / responder.PASTA / "img"
        pasta.mkdir()
        (pasta / "0123456789ab.jpg").write_bytes(b"jpg")
        self.assertEqual(responder.imagem(self.pasta, "0123456789ab.jpg"), ("image/jpeg", b"jpg"))
        (pasta.parent / "fora.jpg").write_bytes(b"fora")
        self.assertIsNone(responder.imagem(self.pasta, "../fora.jpg"))

    def test_respostas_vem_primeiro_e_nao_exigem_rascunho_nem_expiram_em_24h(self):
        self.escrever(self.item("1", 1), self.item("4", 2))
        self.escrever_responderam(
            self.recebido("2", reply=""),
            self.recebido("3", acima=None),
            self.recebido("4", respondido=True),
        )
        resposta, outro = responder.dados(self.pasta)["itens"]
        self.assertEqual((resposta["id"], outro["id"]), ("2", "1"))
        self.assertEqual(resposta["rascunhos"], {"reply": ""})
        self.assertEqual(resposta["acima"]["texto"], "Usei uma forma menor.")
        self.assertTrue(resposta["responderam"])
        responder.registrar(self.pasta, {"id": "2", "o_que": "nao_serve"})
        self.escrever_responderam(self.recebido("2"))
        self.assertEqual(self.ids(), ["1", "4"])

    def test_coleta_invalida_avisa_sem_apagar_sininho(self):
        self.escrever(self.item("1", 1))
        self.escrever_responderam()
        arquivo = self.pasta.parent / responder.PASTA / responder.RESPONDERAM
        for corpo in ("[", "{}"):
            with self.subTest(corpo=corpo):
                arquivo.write_text(corpo, encoding="utf-8")
                dados = responder.dados(self.pasta)
                self.assertTrue(dados["falha"])
                self.assertEqual([i["id"] for i in dados["itens"]], ["1"])

    def test_registro_invalido_da_coleta_nao_tira_o_rascunho_comum(self):
        self.escrever(self.item("1", 1))
        sem_estado = self.recebido("1")
        del sem_estado["respondido"]
        for ruim in (self.recebido("1", acima=None), self.recebido("1", publicado_em="ontem"), sem_estado):
            with self.subTest(ruim=ruim):
                self.escrever_responderam(ruim)
                [comum] = responder.dados(self.pasta)["itens"]
                self.assertEqual((comum["id"], comum["responderam"]), ("1", False))
        self.escrever_responderam(self.recebido("1"))
        [recebido] = responder.dados(self.pasta)["itens"]
        self.assertTrue(recebido["responderam"])

    def test_mencao_no_fio_e_marca_booleana_e_nao_data_futura(self):
        self.escrever_responderam(
            self.recebido("2", mencao_no_fio="true"),
            self.item("3", -1, respondido=False, acima={"autor": "exemplo_caio", "texto": "Pintei o vaso."}),
        )
        [ficha] = responder.dados(self.pasta)["itens"]
        self.assertEqual((ficha["id"], ficha["mencao_no_fio"]), ("2", False))

    def test_bordas_da_entrada_antiga_e_da_folga(self):
        agora = marcar.agora_no_fuso(self.pasta)
        pares = [("1", agora - responder.DIA), ("2", agora - responder.DIA - timedelta(seconds=1))]
        comuns = [self.item(numero, 0, publicado_em=hora.isoformat()) for numero, hora in pares]
        self.escrever(*comuns, dias=1)
        no_limite = agora + responder.FOLGA
        pares = [("3", no_limite), ("4", no_limite + timedelta(seconds=1))]
        self.escrever_responderam(*(self.recebido(numero, publicado_em=hora.isoformat()) for numero, hora in pares))
        with mock.patch.object(marcar, "agora_no_fuso", return_value=agora):
            self.assertEqual(self.ids(), ["3"])

    def test_exige_status_e_contexto_confirmados_sem_interromper_a_lista(self):
        self.escrever_responderam(
            "inválido",
            {"id": 80},
            self.recebido("80", respondido=0),
            self.recebido("81", respondido=None),
            self.recebido("82", acima={"texto": "Pote."}),
            self.recebido("83", acima={"autor": "exemplo_caio", "texto": " "}),
            self.recebido("84", mencao_no_fio=1),
            self.recebido("85", mencao_no_fio=True),
        )
        dados = responder.dados(self.pasta)
        self.assertFalse(dados["falha"])
        direto, mencao = dados["itens"]
        self.assertEqual((direto["id"], direto["mencao_no_fio"]), ("84", False))
        self.assertEqual((mencao["id"], mencao["mencao_no_fio"]), ("85", True))
        self.assertEqual(direto["link"], self.recebido("84")["link"])
        self.assertEqual(direto["rascunhos"]["reply"], self.recebido("84")["reply"])

    def test_o_aviso_junta_so_os_novos_que_ainda_estao_na_lista(self):
        self.escrever(self.item("1", 1), self.item("2", 2), self.item("3", 30))
        arquivo = self.pasta.parent / responder.PASTA / "aviso.json"
        arquivo.write_text(json.dumps({"quando": "q1", "ids": ["1", "2", "3"], "avisados": []}), encoding="utf-8")
        self.assertEqual(
            responder.resumo(self.pasta), {"responder": 2, "aviso_responder": {"quando": "q1", "novos": 2}}
        )
        for numero in ("1", "2"):
            responder.registrar(self.pasta, {"id": numero, "o_que": "nao_serve"})
        self.assertEqual(responder.resumo(self.pasta), {"responder": 0, "aviso_responder": None})

    def test_pedido_que_nao_serve_nao_anota_nada(self):
        self.escrever(self.item("1", 1))
        for pedido in (
            {"id": "9", "o_que": "nao_serve"},
            {"id": "1", "o_que": "curti"},
            {"id": "1", "o_que": "usei", "tipo": "reply", "texto": " "},
        ):
            with self.assertRaises(revisar.Recusa):
                responder.registrar(self.pasta, pedido)
        self.assertFalse((self.pasta.parent / responder.PASTA / "retorno.jsonl").exists())


class PeloApp(ComRascunhos):
    def setUp(self):
        super().setUp()
        self.servidor = app.servidor(self.pasta, 0, Path(app.__file__).with_name("telas"), None)
        self.servidor.avisar = lambda *_: None
        threading.Thread(target=self.servidor.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(self.servidor.server_close)
        self.addCleanup(self.servidor.shutdown)

    def pedir(self, caminho, corpo=None, cabecalho=True):
        url = f"http://127.0.0.1:{self.servidor.server_port}/app/{caminho}"
        cabecalhos = {mao.CABECALHO: "1"} if cabecalho else {}
        pedido = urllib.request.Request(url, data=corpo and json.dumps(corpo).encode(), headers=cabecalhos)
        with urllib.request.urlopen(pedido, timeout=5) as resposta:
            return json.loads(resposta.read())

    def test_a_lista_conta_no_app_e_o_toque_fica_gravado(self):
        self.escrever(self.item("1", 1, texto=COISA))
        self.assertEqual(self.pedir("dados.json")["responder"], 1)
        self.assertEqual(self.pedir("responder.json")["itens"][0]["texto"], COISA)
        self.pedir("responder", {"id": "1", "o_que": "nao_serve"})
        self.assertEqual(self.pedir("responder.json")["itens"], [])

    def test_sem_o_cabecalho_nao_anota(self):
        self.escrever(self.item("1", 1))
        with self.assertRaises(urllib.error.HTTPError) as erro:
            self.pedir("responder", {"id": "1", "o_que": "nao_serve"}, cabecalho=False)
        self.assertEqual(erro.exception.code, 403)
        self.assertEqual(self.ids(), ["1"])
