import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from scripts import apagar_teste
from scripts.apagar_teste import TEXTO, Ambiente, Enderecos

CONTAS = {"instagram": "conta-falsa", "linkedin": "perfil-falso", "tiktok": "conta-falsa"}
CHAVE = "chave-falsa-que-nunca-aparece"
URN = "urn:li:share:7540000000000000001"
LINKS = {"instagram": "https://www.instagram.com/reel/AbCdEf12345/", "linkedin": f"https://www.linkedin.com/feed/update/{URN}"}
AUTOR = "https://www.linkedin.com/in/{}?trk=public_post_embed_feed-actor-name"


class Mundo:
    def __init__(self, rede):
        self.rede, self.pedidos = rede, []
        self.post = {
            "id": "b1", "status": "sent", "text": TEXTO, "sentAt": "2026-12-26T20:01:00.000Z", "externalLink": LINKS[rede],
            "channelService": rede, "channel": {"name": CONTAS[rede]},
        }
        self.midias = {
            "900": self.midia("900", LINKS["instagram"], TEXTO),
            "901": self.midia("901", "https://www.instagram.com/reel/PostDeVerdade/", "Um post de verdade"),
        }
        self.conta_instagram = CONTAS["instagram"]
        self.publicos, self.autor, self.texto = {URN}, CONTAS["linkedin"], TEXTO
        self.apagar = "apaga"
        self.acesso_caiu = False

    @staticmethod
    def midia(numero, link, texto):
        return {"id": numero, "permalink": link, "caption": texto, "timestamp": "2026-12-26T20:01:20+0000", "username": CONTAS["instagram"]}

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
        self.responder(200, {"data": {"post": self.server.mundo.post}})

    def do_GET(self):
        mundo, caminho = self.server.mundo, unquote(urlsplit(self.path).path).strip("/")
        mundo.pedidos.append(("GET", caminho))
        if caminho.startswith("embed/"):
            if caminho.rsplit("/", 1)[1] not in mundo.publicos:
                return self.responder(404, "")
            return self.responder(200, f'<a href="{AUTOR.format(mundo.autor)}">x</a><p>{mundo.texto}</p>')
        if mundo.acesso_caiu:
            return self.responder(400, {"error": {"code": 190}})
        if caminho == "me":
            return self.responder(200, {"id": "1"})
        if caminho == "me/accounts":
            return self.responder(200, {"data": [{"instagram_business_account": {"id": "77", "username": mundo.conta_instagram}}]})
        if caminho == "77/media":
            return self.responder(200, {"data": [{"id": m["id"], "permalink": m["permalink"]} for m in mundo.midias.values()]})
        if caminho in mundo.midias:
            return self.responder(200, mundo.midias[caminho])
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
        for nome, dados in (("buffer", {"chave": CHAVE}), ("instagram-apagar", {"token": CHAVE}), ("linkedin-apagar", {"token": CHAVE})):
            arquivo = self.pasta / nome / ("chave.json" if nome == "buffer" else "acesso.json")
            arquivo.parent.mkdir()
            arquivo.write_text(json.dumps(dados))
            arquivo.chmod(0o600)
        contas = self.pasta / "apagador/contas.json"
        contas.parent.mkdir()
        contas.write_text(json.dumps(CONTAS))
        contas.chmod(0o600)
        self.registrar()

    def registrar(self, conta=None, aceito="b1", guardado="b1", hora="26/12 17:00:10"):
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
            self.registrar(hora="26/12 12:00:10")
            self.recusa("a hora em que saiu")

    def test_buffer_mostra_algo_diferente(self):
        casos = {
            "o texto": {"text": TEXTO + " x"}, "a conta é outra": {"channel": {"name": "outra"}}, "outro post": {"id": "b9"},
            "não publicado": {"status": "scheduled"}, "a hora": {"sentAt": None}, "o link do Buffer": {"externalLink": None},
        }
        for _ in self.nas_duas():
            certo = self.mundo.post
            for trecho, troca in casos.items():
                with self.subTest(trecho):
                    self.mundo.post = {**certo, **troca}
                    self.recusa(trecho)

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
        casos = {"o texto": {"caption": "outro"}, "a hora": {"timestamp": "2026-12-26T21:01:20+0000"}, "a conta": {"username": "outra"}}
        certo = self.mundo.midias["900"]
        for trecho, troca in casos.items():
            with self.subTest(trecho):
                self.mundo.midias["900"] = {**certo, **troca}
                self.recusa(f"no Instagram {trecho}")

    def test_chave_abre_outra_conta(self):
        self.mundo.conta_instagram = "outra"
        self.recusa("achei 0")

    def test_acesso_que_cai_depois_nao_vale_como_prova(self):
        self.mundo.apagar = "derruba o acesso"
        self.assertEqual(self.rodar(), 2)


class TestLinkedIn(Base):
    def setUp(self):
        self.preparar("linkedin")

    def test_a_pagina_mostra_algo_diferente(self):
        self.mundo.autor = "outra"
        self.recusa("o autor é outro")
        self.mundo.autor, self.mundo.texto = CONTAS["linkedin"], "outro texto"
        self.recusa("o texto")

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
