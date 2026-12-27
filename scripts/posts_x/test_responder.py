import json
import threading
from unittest.mock import patch
from unittest import mock
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime, timedelta, timezone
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


class PorVersao(ComRascunhos):
    def setUp(self):
        super().setUp()
        pasta = self.pasta.parent / responder.PASTA
        pasta.mkdir(parents=True, exist_ok=True)
        (pasta / responder.LIGADO).touch()

    def consumidor(self, pedido, estado, motivo=""):
        linha = {campo: pedido[campo] for campo in ("id", "tipo", "versao", "quando")}
        arquivo = self.pasta.parent / responder.PASTA / responder.ANDAMENTO
        arquivo.write_text(json.dumps({"pedidos": [linha | {"estado": estado, "motivo": motivo}]}))

    def depois(self, horas):
        hora = marcar.agora_no_fuso(self.pasta) + timedelta(hours=horas)
        return patch.object(responder.marcar, "agora_no_fuso", return_value=hora)

    def item_1(self):
        return responder.dados(self.pasta)["itens"][0]

    def toque(self, o_que, tipo="reply", **mais):
        item = self.item_1()
        pedido = {"id": "1", "o_que": o_que, "tipo": tipo, "versao": item["versoes"][tipo], "texto": ""}
        responder.registrar(self.pasta, pedido | {"rascunho": item["rascunhos"][tipo]} | mais)

    def test_nota_e_recusa_nao_tocam_o_retorno_nem_o_outro_lado(self):
        self.escrever(self.item("1", 1))
        self.toque("nota", texto="mais curto")
        self.assertEqual([n["texto"] for n in self.item_1()["notas"]["reply"]], ["mais curto"])
        self.toque("recusada", rascunho="Editado antes de recusar")
        self.assertEqual(list(self.item_1()["rascunhos"]), ["quote"])
        self.assertEqual((responder.resumo(self.pasta)["responder"], self.item_1()["notas"]), (1, {"quote": []}))
        self.assertFalse((self.pasta.parent / responder.PASTA / "retorno.jsonl").exists())

    def test_versao_vencida_e_alvo_errado_sao_recusados_e_a_nova_volta(self):
        self.escrever(self.item("1", 1, quote=""))
        velha = self.item_1()["versoes"]["reply"]
        self.escrever(self.item("1", 1, quote="", reply="Outro texto?"))
        for mais in ({"versao": velha}, {"id": "2"}, {"tipo": "quote"}):
            with self.subTest(mais=mais), self.assertRaises(revisar.Recusa):
                pedido = {"id": "1", "o_que": "recusada", "tipo": "reply", "rascunho": "x"}
                responder.registrar(self.pasta, pedido | {"versao": self.item_1()["versoes"]["reply"]} | mais)
        self.toque("devolvida")
        self.assertEqual(self.item_1()["refazendo"], ["reply"])
        self.escrever(self.item("1", 1, quote="", reply="Terceiro texto?"))
        self.assertEqual(self.item_1()["rascunhos"], {"reply": "Terceiro texto?"})

    def test_texto_aberto_da_versao_recusada_nao_contamina_a_nova(self):
        self.escrever(self.item("1", 1, quote=""))
        responder.registrar(self.pasta, {"id": "1", "o_que": "usei", "tipo": "reply", "texto": "Editado e aberto"})
        self.toque("recusada")
        self.escrever(self.item("1", 1, quote="", reply="Versão nova?"))
        self.assertEqual((self.item_1()["rascunhos"], self.item_1()["abertos"]), ({"reply": "Versão nova?"}, []))
        self.assertEqual([linha["o_que"] for linha in self.anotado()], ["usei"])

    def test_retorno_antigo_continua_valendo(self):
        self.escrever(self.item("1", 1), self.item("2", 2))
        responder.registrar(self.pasta, {"id": "2", "o_que": "nao_serve"})
        responder.registrar(self.pasta, {"id": "1", "o_que": "usei", "tipo": "reply", "texto": "Aberto"})
        self.toque("nota", texto="ok")
        responder.registrar(self.pasta, {"id": "1", "o_que": "postei", "tipo": "reply"})
        self.assertEqual(self.ids(), [])
        responder.registrar(self.pasta, {"id": "1", "o_que": "desfazer"})
        self.assertEqual((self.ids(), [n["texto"] for n in self.item_1()["notas"]["reply"]]), (["1"], ["ok"]))

    def test_refazer_da_ultima_caixa_fica_pendente_ate_vir_outro(self):
        self.escrever(self.item("1", 1, quote=""))
        self.toque("devolvida", texto="sem pergunta")
        self.assertEqual((self.ids(), self.item_1()["refazendo"]), (["1"], ["reply"]))
        self.assertEqual(responder.resumo(self.pasta)["responder"], 0)
        [pendente] = responder.pendentes(self.pasta)
        self.assertEqual((pendente["id"], pendente["tipo"], pendente["texto"]), ("1", "reply", "sem pergunta"))
        with self.assertRaises(revisar.Recusa):
            responder.registrar(self.pasta, {"id": "1", "o_que": "usei", "tipo": "reply", "texto": "x"})
        self.toque("retomada")
        self.assertEqual((self.item_1()["refazendo"], responder.pendentes(self.pasta)), ([], []))
        self.toque("devolvida")
        self.escrever(self.item("1", 1, quote="", reply="Veio outro?"))
        self.assertEqual((self.item_1()["refazendo"], responder.pendentes(self.pasta)), ([], []))

    def test_recusa_posterior_e_postei_anulam_o_refazer(self):
        self.escrever(self.item("1", 1), self.item("2", 2))
        responder.registrar(self.pasta, {"id": "1", "o_que": "usei", "tipo": "reply", "texto": "Aberto"})
        self.toque("devolvida")
        responder.registrar(self.pasta, {"id": "1", "o_que": "postei", "tipo": "reply"})
        self.assertEqual(responder.pendentes(self.pasta), [])
        responder.registrar(self.pasta, {"id": "1", "o_que": "desfazer"})
        self.toque("recusada")
        self.assertEqual(responder.pendentes(self.pasta), [])
        self.assertEqual(list(self.item_1()["rascunhos"]), ["quote"])

    def test_notas_de_textos_editados_diferentes_nao_se_misturam(self):
        self.escrever(self.item("1", 1))
        for texto, nota in (("Edição A", "nota da A"), ("Edição B", "nota da B"), ("Edição A", "A de novo")):
            self.toque("nota", texto=nota, rascunho=texto)
        self.assertEqual(
            self.item_1()["notas"]["reply"],
            [{"rascunho": "Edição A", "texto": "A de novo"}, {"rascunho": "Edição B", "texto": "nota da B"}],
        )

    def test_prazo_vencido_na_espera_preserva_e_so_nao_refaz(self):
        self.escrever(self.item("1", 1, quote=""))
        self.toque("devolvida", texto="mais curto", rascunho="Editado")
        with self.depois(3):
            item = self.item_1()
            self.assertEqual((item["sem_refazer"], item["pedidos"]), ("prazo", {"reply": "mais curto"}))
            self.assertEqual(item["rascunhos"], {"reply": "Editado"})
            with self.assertRaisesRegex(revisar.Recusa, "3 h"):
                self.toque("devolvida")
            self.toque("retomada")
            self.assertEqual(self.item_1()["rascunhos"], {"reply": "Editado"})
            with self.assertRaisesRegex(revisar.Recusa, "3 h"):
                self.toque("devolvida")
            self.toque("nota", texto="fica")
            self.toque("recusada")
            self.assertEqual(self.ids(), [])

    def test_falha_fica_visivel_e_so_um_toque_tenta_de_novo(self):
        self.escrever(self.item("1", 1, quote=""))
        self.toque("devolvida", texto="mais curto", rascunho="Editado")
        [primeiro] = responder.pendentes(self.pasta)
        for estado, motivo, visto in (("gerando", "", "gerando"), ("espera", "teto", "teto")):
            self.consumidor(primeiro, estado, motivo)
            self.assertEqual(self.item_1()["andamento"], {"reply": visto})
            with self.assertRaisesRegex(revisar.Recusa, "já está guardado"):
                self.toque("devolvida")
        self.consumidor(primeiro, "falhou", "vazia")
        item = self.item_1()
        self.assertEqual((item["andamento"], item["pedidos"]), ({"reply": "vazia"}, {"reply": "mais curto"}))
        self.assertEqual(item["rascunhos"], {"reply": "Editado"})
        self.toque("devolvida", texto="mais curto")
        self.assertEqual(self.item_1()["andamento"], {"reply": ""})
        self.assertNotEqual(responder.pendentes(self.pasta)[0]["quando"], primeiro["quando"])

    def test_relogio_congelado_nao_repete_a_tentativa(self):
        self.escrever(self.item("1", 1, quote=""))
        parado = datetime.now(timezone.utc).replace(microsecond=0)
        antigo = self.pasta.parent / responder.PASTA / responder.DECISOES
        item = self.item_1()
        velha = {"id": "1", "tipo": "reply", "versao": item["versoes"]["reply"], "o_que": "devolvida"}
        antigo.write_text(json.dumps(velha | {"quando": parado.isoformat(timespec="seconds")}) + "\n")
        with patch.object(responder, "datetime", wraps=datetime) as relogio:
            relogio.now.return_value = parado
            vistos = [responder.pendentes(self.pasta)[0]]
            for _ in range(2):
                self.toque("retomada")
                self.toque("devolvida")
                vistos.append(responder.pendentes(self.pasta)[0])
        self.assertEqual(len({pedido["quando"] for pedido in vistos}), 3)
        self.consumidor(vistos[0], "falhou", "vazia")
        self.assertEqual(self.item_1()["andamento"], {"reply": ""})

    def test_sem_consumidor_ligado_nao_aceita_refazer(self):
        (self.pasta.parent / responder.PASTA / responder.LIGADO).unlink()
        self.escrever(self.item("1", 1))
        self.assertEqual(self.item_1()["sem_refazer"], "desligado")
        with self.assertRaisesRegex(revisar.Recusa, "não está ligado"):
            self.toque("devolvida")
        self.toque("nota", texto="ok")
        self.toque("recusada")
        self.assertEqual(list(self.item_1()["rascunhos"]), ["quote"])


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
