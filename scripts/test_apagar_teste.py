import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock
from urllib.parse import unquote, urlsplit

from scripts import apagar_teste
from scripts.apagar_teste import TEXTO, Ambiente, Enderecos, LinkedIn

CONTAS = {"instagram": "conta-falsa", "linkedin": "perfil-falso", "tiktok": "conta-falsa"}
CHAVE = "chave-falsa-que-nunca-aparece"
URN = "urn:li:share:7540000000000000001"
LINKS = {
    "instagram": "https://www.instagram.com/perfil_teste/reel/Ensaio900/",
    "linkedin": f"https://www.linkedin.com/feed/update/{URN}",
}
PAGINA = """<a href="{autor}">x</a><p class="c" dir="ltr" data-test-id="main-feed-activity-embed-card__commentary">{texto}</p>
<p data-test-id="comentario">{comentario}</p>"""
AUTOR = "/in/{}?trk=feed-actor-name"


class Mundo:
    def __init__(self, rede):
        self.rede, self.pedidos = rede, []
        self.post = {
            "id": "b1",
            "status": "sent",
            "text": TEXTO,
            "sentAt": "2026-12-26T20:01:00.000Z",
            "externalLink": LINKS[rede],
            "channelService": rede,
            "channel": {"name": CONTAS[rede]},
        }
        self.midias = {
            "900": self.midia("900", LINKS["instagram"], TEXTO),
            "901": self.midia("901", "https://www.instagram.com/perfil_teste/p/Noticia901/", "Notícia da semana"),
        }
        self.conta_instagram = CONTAS["instagram"]
        self.publicos, self.autor, self.texto = {URN}, CONTAS["linkedin"], TEXTO
        self.comentario, self.pagina_fora, self.leitura = "Um comentário", 404, None
        self.apagar = "apaga"
        self.acesso_caiu = False
        self.buffer, self.detalhe = (200, {}), {}

    @staticmethod
    def midia(numero, link, texto):
        return {
            "id": numero,
            "permalink": link,
            "caption": texto,
            "timestamp": "2026-12-26T20:01:20+0000",
            "username": CONTAS["instagram"],
        }

    def apagados(self):
        return [caminho for metodo, caminho in self.pedidos if metodo == "DELETE"]


class Atendente(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def responder(self, codigo, corpo):
        corpo = corpo.encode() if isinstance(corpo, str) else json.dumps(corpo).encode()
        self.send_response(codigo)
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        codigo, troca = self.server.mundo.buffer
        self.responder(codigo, {"data": {"post": self.server.mundo.post}, **troca})

    def pagina_do_linkedin(self, mundo, alvo):
        if alvo not in mundo.publicos:
            return self.responder(mundo.pagina_fora, "")
        pagina = PAGINA.format(autor=AUTOR.format(mundo.autor), texto=mundo.texto, comentario=mundo.comentario)
        return self.responder(200, pagina)

    def do_GET(self):
        mundo, caminho = self.server.mundo, unquote(urlsplit(self.path).path).strip("/")
        mundo.pedidos.append(("GET", caminho))
        if caminho.startswith("embed/"):
            return self.pagina_do_linkedin(mundo, caminho.rsplit("/", 1)[1])
        if mundo.leitura and mundo.apagados():
            return self.responder(400, mundo.leitura)
        if mundo.acesso_caiu:
            return self.responder(400, {"error": {"code": 190}})
        if caminho == "me":
            return self.responder(200, {"id": "1"})
        if caminho == "me/accounts":
            return self.responder(
                200, {"data": [{"instagram_business_account": {"id": "77", "username": mundo.conta_instagram}}]}
            )
        if caminho == "77/media":
            return self.responder(
                200, {"data": [{"id": m["id"], "permalink": m["permalink"]} for m in mundo.midias.values()]}
            )
        if caminho in mundo.midias:
            return self.responder(200, {**mundo.midias[caminho], **mundo.detalhe})
        return self.responder(400, {"error": {"code": 100, "error_subcode": 33}})

    def do_DELETE(self):
        mundo, alvo = self.server.mundo, unquote(urlsplit(self.path).path).rsplit("/", 1)[1]
        mundo.pedidos.append(("DELETE", alvo))
        if mundo.apagar != "ignora":
            mundo.midias.pop(alvo, None)
            mundo.publicos.discard(alvo)
        if mundo.apagar == "derruba o acesso":
            mundo.acesso_caiu = True
        if mundo.apagar == "cai":
            return self.connection.close()
        return self.responder(200, {"success": True})


class Base(unittest.TestCase):
    def preparar(self, rede):
        self.mundo, self.rede, self.falas = Mundo(rede), rede, []
        servidor = ThreadingHTTPServer(("127.0.0.1", 0), Atendente)
        servidor.mundo = self.mundo
        threading.Thread(target=servidor.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.shutdown)
        self.enderecos = Enderecos(*[f"http://127.0.0.1:{servidor.server_port}"] * 4)
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name)
        for nome, dados in (
            ("buffer", {"chave": CHAVE}),
            ("instagram-apagar", {"token": CHAVE}),
            ("linkedin-apagar", {"token": CHAVE}),
        ):
            arquivo = self.pasta / nome / ("chave.json" if nome == "buffer" else "acesso.json")
            arquivo.parent.mkdir()
            arquivo.write_text(json.dumps(dados))
            arquivo.chmod(0o600)
        contas = self.pasta / "apagador/contas.json"
        contas.parent.mkdir()
        contas.write_text(json.dumps(CONTAS))
        contas.chmod(0o600)
        self.registrar()

    def registrar(self, conta=None, aceito="b1", guardado="b1", hora="2026-12-26T17:00:10-03:00"):
        linhas = [
            {"rede": self.rede, "passo": "conta", "conta": conta or CONTAS[self.rede]},
            {"rede": self.rede, "passo": "pedido aceito", "numero": aceito, "hora": hora},
        ]
        (self.pasta / "ao-vivo.jsonl").write_text("\n".join(json.dumps(linha) for linha in linhas))
        (self.pasta / f"ao-vivo-{self.rede}.id").write_text(guardado)

    def rodar(self, apagar=True):
        ambiente = Ambiente(self.pasta, self.pasta, self.enderecos, lambda _: None, self.falas.append)
        codigo = apagar_teste.rodar(self.rede, apagar, ambiente)
        self.assertNotIn(CHAVE, " ".join(self.falas))
        return codigo

    def recusa(self, trecho):
        self.assertEqual(self.rodar(), 1)
        self.assertEqual(self.mundo.apagados(), [])
        self.assertIn("NÃO APAGUEI", self.falas[-1])
        self.assertIn(trecho, self.falas[-1])


class TestAsDuasRedes(Base):
    ALVOS = {"instagram": "900", "linkedin": URN}

    def nas_duas(self):
        for rede in self.ALVOS:
            self.preparar(rede)
            yield rede

    def test_apaga_so_o_post_do_teste_e_prova(self):
        for rede in self.nas_duas():
            self.assertEqual(self.rodar(), 0)
            self.assertEqual(self.mundo.apagados(), [self.ALVOS[rede]])
            self.assertIn("901", self.mundo.midias)
            self.assertIn("APAGADO", self.falas[-1])

    def test_sem_a_ordem_so_confere(self):
        for _ in self.nas_duas():
            self.assertEqual(self.rodar(apagar=False), 0)
            self.assertEqual(self.mundo.apagados(), [])

    def test_resposta_perdida_nao_repete_e_a_leitura_decide(self):
        for _ in self.nas_duas():
            self.mundo.apagar = "cai"
            self.assertEqual(self.rodar(), 0)
            self.assertEqual(len(self.mundo.apagados()), 1)

    def test_rede_diz_que_apagou_e_o_post_segue_no_ar(self):
        for _ in self.nas_duas():
            self.mundo.apagar = "ignora"
            self.assertEqual(self.rodar(), 2)
            self.assertEqual(len(self.mundo.apagados()), 1)
            self.assertIn("NÃO SEI", self.falas[-1])

    def test_id_que_o_teste_nao_criou(self):
        for _ in self.nas_duas():
            self.registrar(guardado="b2")
            self.recusa("não é o que o nosso teste criou")

    def test_registro_de_outra_conta(self):
        for _ in self.nas_duas():
            self.registrar(conta="outra")
            self.recusa("a conta do registro")

    def test_hora_do_registro_longe_da_saida(self):
        for _ in self.nas_duas():
            self.registrar(hora="2026-12-26T12:00:10-03:00")
            self.recusa("a hora em que saiu")

    def test_legado_sem_ano_nao_adota_o_ano_da_rede(self):
        for rede in self.nas_duas():
            with self.subTest(rede=rede):
                self.registrar(hora="26/12 17:00:10")
                self.mundo.post["sentAt"] = "2027-12-26T20:01:00Z"
                self.mundo.midias["900"]["timestamp"] = "2027-12-26T20:01:00Z"
                codigo = self.rodar()
                self.assertEqual(self.mundo.apagados(), [])
                self.assertEqual(codigo, 1)

    def test_registro_incompleto_nao_autoriza_nem_consulta_o_buffer(self):
        for rede in self.nas_duas():
            for hora in (
                None,
                "26/12 17:00:10",
                "2026-12-26T17:00:10",
                "2026-12-26",
                "2026-12-26T17:00:10-02:60",
                "2026-02-29T17:00:10Z",
                "2026-12-26T20:01Z",
            ):
                with (
                    self.subTest(rede=rede, hora=hora),
                    mock.patch.object(apagar_teste, "conferir_no_buffer") as consulta,
                ):
                    self.registrar(hora=hora)
                    self.recusa("registro")
                    consulta.assert_not_called()

    def test_outro_ano_mesmo_dia_e_hora_nao_apaga(self):
        for rede in self.nas_duas():
            for ano in (2025, 2027):
                with self.subTest(rede=rede, ano=ano):
                    self.registrar(hora=f"{ano}-12-26T17:01:00-03:00")
                    self.recusa("a hora em que saiu")

    def test_mostra_o_ano_e_o_fuso_na_conferencia(self):
        for _ in self.nas_duas():
            self.assertEqual(self.rodar(apagar=False), 0)
            self.assertIn("2026-12-26T17:01:00-03:00", self.falas[0])

    def test_instante_da_rede_sem_fuso_nao_apaga(self):
        for rede in self.nas_duas():
            with self.subTest(rede=rede):
                self.mundo.post["sentAt"] = "2026-12-26T20:01:00"
                self.recusa("a hora do post na rede")

    def test_virada_de_ano_respeita_o_instante_e_os_dois_limites(self):
        casos = (
            ("2026-12-31T23:59:50-03:00", "2027-01-01T03:00:10Z", True),
            ("2026-12-31T23:55:00-03:00", "2027-01-01T03:10:00Z", True),
            ("2026-12-31T23:55:00-03:00", "2027-01-01T03:10:01Z", False),
            ("2027-01-01T00:10:00-03:00", "2027-01-01T02:55:00Z", True),
            ("2027-01-01T00:10:00-03:00", "2027-01-01T02:54:59Z", False),
            ("2027-01-01T02:55:00Z", "2026-12-31T23:55:00-03:00", True),
            ("2026-12-31T23:55:00-03:00", "2027-01-01T03:10:00.000001Z", False),
            ("2026-12-31T23:59:50Z", "2027-01-01T00:00:10Z", True),
        )
        for hora, saiu, permitido in casos:
            for rede in self.nas_duas():
                with self.subTest(rede=rede, hora=hora, saiu=saiu):
                    self.registrar(hora=hora)
                    self.mundo.post["sentAt"] = saiu
                    self.mundo.midias["900"]["timestamp"] = saiu
                    codigo = self.rodar()
                    self.assertEqual(self.mundo.apagados(), [self.ALVOS[rede]] if permitido else [])
                    self.assertEqual(codigo, 0 if permitido else 1)
                    self.assertIn("APAGADO" if permitido else "a hora em que saiu", self.falas[-1])

    def test_buffer_mostra_algo_diferente(self):
        casos = {
            "o texto": {"text": TEXTO + " x"},
            "a conta é outra": {"channel": {"name": "outra"}},
            "outro post": {"id": "b9"},
            "não publicado": {"status": "scheduled"},
            "a hora": {"sentAt": None},
            "o link do Buffer": {"externalLink": None},
        }
        for _ in self.nas_duas():
            certo = self.mundo.post
            for trecho, troca in casos.items():
                with self.subTest(trecho):
                    self.mundo.post = {**certo, **troca}
                    self.recusa(trecho)

    def test_buffer_que_responde_com_erro_nao_autoriza_apagar(self):
        for _ in self.nas_duas():
            for buffer in ((401, {}), (200, {"errors": [{"message": "x"}]}), (200, {"data": {"post": None}})):
                with self.subTest(buffer):
                    self.mundo.buffer = buffer
                    self.recusa("o Buffer não mostrou o post")

    def test_buffer_mostra_post_de_outra_rede(self):
        for _ in self.nas_duas():
            self.mundo.post["channelService"] = "facebook"
            self.recusa("outro post")

    def test_chave_com_quebra_de_linha(self):
        for rede in self.nas_duas():
            for arquivo, campo in ((f"{rede}-apagar/acesso.json", "token"), ("buffer/chave.json", "chave")):
                with self.subTest(rede=rede, arquivo=arquivo):
                    certo = (self.pasta / arquivo).read_text()
                    (self.pasta / arquivo).write_text(json.dumps({campo: CHAVE + "\n"}))
                    self.recusa("quebra de linha")
                    (self.pasta / arquivo).write_text(certo)

    def test_sem_registro_e_sem_chave(self):
        for rede in self.nas_duas():
            contas = self.pasta / "apagador/contas.json"
            contas.rename(contas.with_name("guardado"))
            self.recusa("falta o arquivo local")
            contas.with_name("guardado").rename(contas)
            (self.pasta / f"{rede}-apagar/acesso.json").unlink()
            self.recusa("falta o acesso")
            (self.pasta / f"ao-vivo-{rede}.id").unlink()
            self.recusa("não há registro")


class TestInstagram(Base):
    def setUp(self):
        self.preparar("instagram")

    def test_o_instagram_mostra_algo_diferente(self):
        casos = {
            "o texto": {"caption": "outro"},
            "a hora": {"timestamp": "2026-12-26T21:01:20+0000"},
            "a conta": {"username": "outra"},
        }
        certo = self.mundo.midias["900"]
        for trecho, troca in casos.items():
            with self.subTest(trecho):
                self.mundo.midias["900"] = {**certo, **troca}
                self.recusa(f"no Instagram {trecho}")

    def test_chave_abre_outra_conta(self):
        self.mundo.conta_instagram = "outra"
        self.recusa("achei 0")

    def test_sem_acesso_para_ler_nao_apaga(self):
        self.mundo.acesso_caiu = True
        self.recusa("não deixou ler (400, código 190)")

    def test_link_que_nao_aponta_para_um_post_so(self):
        certo = self.mundo.midias["900"]
        self.mundo.midias["902"] = {**certo, "id": "902"}
        self.recusa("achei 2")
        del self.mundo.midias["902"], self.mundo.midias["900"]
        self.recusa("achei 0")

    def test_post_relido_tem_de_ser_o_mesmo(self):
        for detalhe in ({"id": "901"}, {"permalink": self.mundo.midias["901"]["permalink"]}):
            with self.subTest(detalhe):
                self.mundo.detalhe = detalhe
                self.recusa("mostrou outro post")

    def test_acesso_que_cai_depois_nao_vale_como_prova(self):
        self.mundo.apagar = "derruba o acesso"
        self.assertEqual(self.rodar(), 2)

    def test_erro_100_33_no_post_e_em_me_nao_prova_que_sumiu(self):
        self.mundo.leitura = {"error": {"code": 100, "error_subcode": 33}}
        self.assertEqual(self.rodar(), 2)
        self.assertEqual(self.mundo.apagados(), ["900"])
        self.assertIn(("GET", "me"), self.mundo.pedidos)
        self.assertIn("NÃO SEI", self.falas[-1])

    def test_leitura_estranha_depois_de_apagar_da_nao_sei(self):
        self.mundo.leitura = {"error": "texto solto"}
        self.assertEqual(self.rodar(), 2)
        self.assertEqual(self.mundo.apagados(), ["900"])
        self.assertIn("NÃO SEI", self.falas[-1])


class TestLinkedIn(Base):
    def setUp(self):
        self.preparar("linkedin")

    def test_a_pagina_mostra_algo_diferente(self):
        self.mundo.autor = "outra"
        self.recusa("o autor é outro")
        self.mundo.autor, self.mundo.texto = CONTAS["linkedin"], "outro texto"
        self.recusa("o texto")

    def test_o_texto_tem_de_ser_o_do_proprio_post(self):
        for texto, comentario in ((TEXTO + " E mais", ""), (TEXTO + "&lt;/p&gt; E mais", ""), ("outro texto", TEXTO)):
            with self.subTest(texto):
                self.mundo.texto, self.mundo.comentario = texto, comentario
                self.recusa("o texto")

    def test_so_404_prova_que_sumiu(self):
        for codigo in (429, 500, 999):
            with self.subTest(codigo):
                self.mundo.publicos, self.mundo.pagina_fora = {URN}, codigo
                self.assertEqual(self.rodar(), 2)
                self.assertIn("NÃO SEI", self.falas[-1])

    def test_erro_inesperado_ao_apagar_mostra_so_o_tipo(self):
        with mock.patch.object(LinkedIn, "apagar", side_effect=RuntimeError(CHAVE)):
            self.assertEqual(self.rodar(), 2)
        self.assertIn("RuntimeError", self.falas[-2])

    def test_post_que_ja_saiu_do_ar(self):
        self.mundo.publicos.clear()
        self.recusa("não abriu (404)")

    def test_numero_de_atividade_nao_serve(self):
        self.mundo.post["externalLink"] = "https://www.linkedin.com/feed/update/urn:li:activity:7540000000000000001"
        self.recusa("o link do Buffer")


class TestTikTok(Base):
    def test_nunca_apaga(self):
        self.preparar("linkedin")
        self.rede = "tiktok"
        self.recusa("se apaga no app")
        self.assertEqual(self.mundo.pedidos, [])


if __name__ == "__main__":
    unittest.main()
